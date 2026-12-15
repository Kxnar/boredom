package main

import (
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"regexp"
	"slices"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

func rankingEnv(t *testing.T, url string) {
	t.Helper()
	t.Setenv("BOREDOM_API_URL", url)
	t.Setenv("BOREDOM_API_SECRET", "worker-token")
	t.Setenv("BOREDOM_IDENTITY_SECRET", "identity")
	t.Setenv("BOREDOM_SEED_SECRET", "puzzles")
}

func TestRankingConfiguration(t *testing.T) {
	t.Setenv("BOREDOM_API_URL", "")
	if r, err := newRanking(); r != nil || err != nil {
		t.Fatalf("offline configuration: %v, %v", r, err)
	}
	for _, url := range []string{"https://example.org/", "http://localhost:8080", "http://127.0.0.1", "http://[::1]"} {
		rankingEnv(t, url)
		if _, err := newRanking(); err != nil {
			t.Errorf("%s: %v", url, err)
		}
	}
	for _, url := range []string{"http://example.org", "http://localhost.example.org", "file:///tmp", "https://user@host", "https://host?token=x", "https://"} {
		rankingEnv(t, url)
		if _, err := newRanking(); err == nil {
			t.Errorf("accepted %s", url)
		}
	}
	for _, name := range []string{"BOREDOM_API_SECRET", "BOREDOM_IDENTITY_SECRET", "BOREDOM_SEED_SECRET"} {
		rankingEnv(t, "https://example.org")
		t.Setenv(name, "")
		if _, err := newRanking(); err == nil {
			t.Errorf("accepted missing %s", name)
		}
	}
}

func TestRankingIdentityAndSeed(t *testing.T) {
	rankingEnv(t, "https://example.org")
	r, err := newRanking()
	if err != nil {
		t.Fatal(err)
	}
	const want = "7e87048898c35039b3608a8921ccf18e56d4d473bfe776879cc442e3f39414a2"
	if r.playerID([]byte("ssh-public-key")) != want || r.playerID([]byte("other")) == want {
		t.Fatal("unexpected key HMAC")
	}
	if r.dailySeed("2026-12-15") != "013eb18ef2785acd78ecd579" || r.dailySeed("2026-12-16") == r.dailySeed("2026-12-15") {
		t.Fatal("unexpected versioned daily seed")
	}
}

var uuidV4 = regexp.MustCompile(`^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$`)

func fakeRanking(t *testing.T, handler func(http.ResponseWriter, string, finishRequest)) *ranking {
	t.Helper()
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
		if req.Method != "POST" || req.Header.Get("Authorization") != "Bearer worker-token" || req.Header.Get("Content-Type") != "application/json" {
			t.Error("missing POST, bearer token or JSON content type")
		}
		var fields map[string]json.RawMessage
		if err := json.NewDecoder(req.Body).Decode(&fields); err != nil {
			t.Error(err)
			return
		}
		data, _ := json.Marshal(fields)
		var body finishRequest
		if err := json.Unmarshal(data, &body); err != nil {
			t.Error(err)
			return
		}
		keys := "player_id day"
		switch req.URL.Path {
		case "/v1/session":
		case "/v1/attempts/start", "/v1/attempts/finish":
			keys += " game attempt_id puzzle_version"
			if !uuidV4.MatchString(body.AttemptID) || !slices.Contains(rankedGames, body.Game) || body.PuzzleVersion != 1 {
				t.Errorf("invalid attempt: %s", data)
			}
			if req.URL.Path == "/v1/attempts/finish" {
				keys += " status elapsed_ms guesses"
				if body.Feedback != "" {
					keys += " feedback"
				}
			}
		default:
			t.Errorf("unknown API path %s", req.URL.Path)
		}
		for _, key := range strings.Fields(keys) {
			if fields[key] == nil {
				t.Errorf("missing %s in %s", key, data)
			}
			delete(fields, key)
		}
		if len(fields) != 0 || len(body.PlayerID) != 64 || len(body.Day) != 10 {
			t.Errorf("wrong request: %s", data)
		}
		handler(w, req.URL.Path, body)
	}))
	t.Cleanup(srv.Close)
	rankingEnv(t, srv.URL+"/")
	r, err := newRanking()
	if err != nil {
		t.Fatal(err)
	}
	return r
}

func writeSnapshot(w http.ResponseWriter, day string) {
	boards := map[string]any{}
	for _, category := range strings.Fields("overall binary crowns circuit patches sudoku fusion five") {
		boards[category] = map[string]any{"top": []any{}, "me": nil}
	}
	row := boardRow{Rank: 1, Alias: "moss-4200", Solved: 1, ElapsedMS: 1200}
	boards["overall"] = map[string]any{"top": []boardRow{row}, "me": row}
	json.NewEncoder(w).Encode(map[string]any{
		"alias": "moss-4200", "day": day, "as_of_ms": time.Now().UnixMilli(), "boards": boards,
		"attempts": map[string]any{"crowns": map[string]any{"status": "won", "elapsed_ms": 1200, "guesses": nil}},
		"stats": map[string]any{"played": 1, "won": 1, "longest_streak": 1, "streak": 1, "sweeps": 0,
			"games": map[string]any{"crowns": map[string]any{"avg_ms": 1200, "best_ms": 1200}}},
	})
}

func TestReservationRejectsRedirectAndWrongUUID(t *testing.T) {
	var calls atomic.Int32
	r := fakeRanking(t, func(w http.ResponseWriter, path string, req finishRequest) {
		if calls.Add(1) == 1 {
			w.Header().Set("Location", "/v1/attempts/start")
			w.WriteHeader(http.StatusTemporaryRedirect)
			return
		}
		fmt.Fprint(w, `{"attempt_id":"wrong"}`)
	})
	req := startRequest{sessionRequest{r.playerID([]byte("key")), "2026-12-15"}, "five", attemptUUID(), 1}
	for range 2 {
		if err := r.reserve(t.Context(), req); err == nil {
			t.Fatal("invalid response authorized a reveal")
		}
	}
	if calls.Load() != 2 {
		t.Fatal("followed Worker redirect")
	}
}
