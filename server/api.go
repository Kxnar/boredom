package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"os"
	"strings"
	"time"
)

type ranking struct {
	baseURL, apiSecret, identitySecret, seedSecret string
	client                                         *http.Client
}

// Go keeps only two idle connections per host by default. Every player talks
// to the same API, so over HTTP/1.1 anything beyond that reconnects each time.
func apiTransport() *http.Transport {
	t := http.DefaultTransport.(*http.Transport).Clone()
	t.MaxIdleConns = 64
	t.MaxIdleConnsPerHost = 64
	t.IdleConnTimeout = 90 * time.Second
	t.TLSHandshakeTimeout = 5 * time.Second
	return t
}

func newRanking() (*ranking, error) {
	base := os.Getenv("BOREDOM_API_URL")
	if base == "" {
		return nil, nil
	}
	u, err := url.Parse(base)
	if err != nil || u.Hostname() == "" || u.User != nil || u.RawQuery != "" || u.ForceQuery || u.Fragment != "" {
		return nil, errors.New("invalid BOREDOM_API_URL")
	}
	host := u.Hostname()
	local := strings.EqualFold(host, "localhost") || host == "127.0.0.1" || host == "::1"
	if u.Scheme != "https" && !(local && u.Scheme == "http") {
		return nil, errors.New("BOREDOM_API_URL requires HTTPS except on localhost")
	}
	r := &ranking{
		baseURL:        strings.TrimRight(base, "/"),
		apiSecret:      os.Getenv("BOREDOM_API_SECRET"),
		identitySecret: os.Getenv("BOREDOM_IDENTITY_SECRET"),
		seedSecret:     os.Getenv("BOREDOM_SEED_SECRET"),
		client: &http.Client{
			Timeout:   3 * time.Second,
			Transport: apiTransport(),
			// Never forward credentials or a player's request to a redirect target.
			CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
		},
	}
	if r.apiSecret == "" || r.identitySecret == "" || r.seedSecret == "" {
		return nil, errors.New("ranking requires BOREDOM_API_SECRET, BOREDOM_IDENTITY_SECRET and BOREDOM_SEED_SECRET")
	}
	if r.identitySecret == r.seedSecret {
		return nil, errors.New("BOREDOM_IDENTITY_SECRET and BOREDOM_SEED_SECRET must differ")
	}
	return r, nil
}

type sessionRequest struct {
	PlayerID string `json:"player_id"`
	Day      string `json:"day"`
}

type startRequest struct {
	sessionRequest
	Game          string `json:"game"`
	AttemptID     string `json:"attempt_id"`
	PuzzleVersion int    `json:"puzzle_version"`
}

type finishRequest struct {
	startRequest
	Status    string `json:"status"`
	ElapsedMS *int64 `json:"elapsed_ms"`
	Guesses   *int   `json:"guesses"`
	Feedback  string `json:"feedback,omitempty"`
}

type boardRow struct {
	Rank      int    `json:"rank"`
	Alias     string `json:"alias"`
	Solved    int    `json:"solved"`
	ElapsedMS int64  `json:"elapsed_ms"`
	Guesses   *int   `json:"guesses"`
}

// Only these public snapshot fields cross the private control socket.
type snapshot struct {
	Alias    string `json:"alias"`
	Day      string `json:"day"`
	AsOfMS   int64  `json:"as_of_ms"`
	Attempts map[string]struct {
		Status    string `json:"status"`
		ElapsedMS *int64 `json:"elapsed_ms"`
		Guesses   *int   `json:"guesses"`
	} `json:"attempts"`
	Boards map[string]struct {
		Top []boardRow `json:"top"`
		Me  *boardRow  `json:"me"`
	} `json:"boards"`
	Stats *struct {
		Played        int `json:"played"`
		Won           int `json:"won"`
		Streak        int `json:"streak"`
		LongestStreak int `json:"longest_streak"`
		Sweeps        int `json:"sweeps"`
		Games         map[string]struct {
			BestMS *int64 `json:"best_ms"`
			AvgMS  *int64 `json:"avg_ms"`
		} `json:"games"`
	} `json:"stats"`
}

type workerStatus int

func (s workerStatus) Error() string { return fmt.Sprintf("ranking API returned HTTP %d", s) }

func (r *ranking) post(ctx context.Context, path string, body, reply any) error {
	data, err := json.Marshal(body)
	if err != nil {
		return err
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, r.baseURL+path, bytes.NewReader(data))
	if err != nil {
		return err
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Authorization", "Bearer "+r.apiSecret)
	res, err := r.client.Do(req)
	if err != nil {
		return err
	}
	defer res.Body.Close()
	if res.StatusCode != http.StatusOK {
		// Go 1.26 only reuses a connection once its response has been read.
		_, _ = io.CopyN(io.Discard, res.Body, 4<<10)
		return workerStatus(res.StatusCode)
	}
	const limit = 128 << 10
	data, err = io.ReadAll(io.LimitReader(res.Body, limit+1))
	if err != nil {
		return err
	}
	if len(data) > limit {
		return errors.New("oversized ranking response")
	}
	return json.Unmarshal(data, reply)
}

func (r *ranking) getSnapshot(ctx context.Context, path string, body any, day string) (*snapshot, error) {
	var s snapshot
	if err := r.post(ctx, path, body, &s); err != nil {
		return nil, err
	}
	if s.Day != day || s.Alias == "" || s.AsOfMS <= 0 || s.Attempts == nil || s.Boards["overall"].Top == nil || s.Stats == nil || s.Stats.Games == nil {
		return nil, errors.New("invalid ranking snapshot")
	}
	for _, game := range rankedGames {
		if s.Boards[game].Top == nil {
			return nil, errors.New("incomplete leaderboard snapshot")
		}
	}
	return &s, nil
}

func (r *ranking) reserve(ctx context.Context, req startRequest) error {
	var reply struct {
		AttemptID string `json:"attempt_id"`
	}
	if err := r.post(ctx, "/v1/attempts/start", req, &reply); err != nil {
		return err
	}
	if reply.AttemptID != req.AttemptID {
		return errors.New("mismatched reservation")
	}
	return nil
}

// Retry ambiguous failures with exactly the original UUID, outcome and time.
func (r *ranking) save(ctx context.Context, req finishRequest) (*snapshot, error) {
	for tries := 0; ; tries++ {
		s, err := r.getSnapshot(ctx, "/v1/attempts/finish", req, req.Day)
		var status workerStatus
		if err == nil || tries == 3 || (errors.As(err, &status) && status < 500 && status != 408 && status != 429) {
			return s, err
		}
		select {
		case <-ctx.Done():
			return nil, ctx.Err()
		case <-time.After(100 * time.Millisecond << tries):
		}
	}
}
