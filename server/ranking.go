package main

import (
	"bufio"
	"context"
	"encoding/json"
	"errors"
	"io"
	"net"
	"net/http"
	"slices"
	"sync"
	"time"
)

type controlEvent struct {
	received  time.Time
	Type      string `json:"type"`
	Game      string `json:"game"`
	AttemptID string `json:"attempt_id"`
	Status    string `json:"status"`
	Guesses   *int   `json:"guesses"`
	Feedback  string `json:"feedback"`
}

type initMessage struct {
	Type     string    `json:"type"`
	Day      string    `json:"day"`
	Seed     string    `json:"seed"`
	Snapshot *snapshot `json:"snapshot"`
}

type startMessage struct {
	Type        string `json:"type"`
	Game        string `json:"game"`
	Mode        string `json:"mode"`
	AttemptID   string `json:"attempt_id,omitempty"`
	StartedAtMS int64  `json:"started_at_ms,omitempty"`
	Message     string `json:"message"`
}

type resultMessage struct {
	Type      string    `json:"type"`
	Game      string    `json:"game"`
	AttemptID string    `json:"attempt_id"`
	Saved     bool      `json:"saved"`
	ElapsedMS int64     `json:"elapsed_ms"`
	Snapshot  *snapshot `json:"snapshot"`
	Message   string    `json:"message"`
}

type rankedAttempt struct {
	startRequest
	started time.Time // zero until the Worker acknowledges this UUID
}

type rankedSession struct {
	*ranking
	sessionRequest
	practice bool
	// Absent means unplayed. A nil entry means the daily attempt is spent.
	attempts map[string]*rankedAttempt
}

var rankedGames = []string{"binary", "crowns", "circuit", "patches", "sudoku", "fusion", "five"}

func sendControl(w io.Writer, message any) error {
	b, err := json.Marshal(message)
	if err != nil {
		return err
	}
	b = append(b, '\n')
	for len(b) > 0 {
		n, err := w.Write(b)
		if err != nil {
			return err
		}
		if n == 0 {
			return io.ErrShortWrite
		}
		b = b[n:]
	}
	return nil
}

func (r *ranking) serve(ctx context.Context, playerID string, control net.Conn) error {
	s := rankedSession{
		ranking:        r,
		sessionRequest: sessionRequest{PlayerID: playerID, Day: time.Now().UTC().Format(time.DateOnly)},
		attempts:       make(map[string]*rankedAttempt),
	}
	stop := context.AfterFunc(ctx, func() { control.SetDeadline(time.Now()) })
	defer stop()
	snap, err := r.getSnapshot(ctx, "/v1/session", s.sessionRequest, s.Day)
	if ctx.Err() != nil {
		return ctx.Err()
	}
	var seed string
	if err != nil {
		s.practice = true
		seed = practiceSeed()
	} else {
		seed = r.dailySeed(s.Day)
		for game := range snap.Attempts {
			s.attempts[game] = nil
		}
	}
	if err := sendControl(control, initMessage{"init", s.Day, seed, snap}); err != nil {
		return err
	}

	defer s.abandon()

	// Timestamp lines independently of Worker requests. Another game can
	// finish while an earlier save is retrying. Serialize HTTP and replies
	// so a slower save never replaces a newer snapshot in Python.
	events := make(chan controlEvent, len(rankedGames)) // one finish per daily game
	var readErr, writeErr error
	go func() {
		readErr = readControl(control, events)
		close(events)
	}()
	for e := range events {
		var reply any
		if e.Type == "finish" {
			reply = s.finish(e)
		} else if writeErr == nil && ctx.Err() == nil {
			reply = s.start(ctx, e.Game)
		}
		if writeErr == nil && reply != nil {
			writeErr = sendControl(control, reply)
			if writeErr != nil {
				// Drain already received finishes even after a disconnect.
				control.SetReadDeadline(time.Now())
			}
		}
	}
	return errors.Join(writeErr, readErr)
}

// A game event is under 200 bytes. This only stops a broken or hostile child
// from growing the server's memory by never sending a newline.
const maxControlLine = 256 << 10

func readLine(r *bufio.Reader) ([]byte, error) {
	var line []byte
	for {
		part, err := r.ReadSlice('\n')
		if len(line)+len(part) > maxControlLine {
			return nil, errors.New("oversized hosted game event")
		}
		line = append(line, part...)
		if err != bufio.ErrBufferFull {
			return line, err
		}
	}
}

func readControl(r io.Reader, events chan<- controlEvent) error {
	reader := bufio.NewReader(r)
	for {
		line, err := readLine(reader)
		if err == io.EOF && len(line) == 0 {
			return nil
		}
		if err != nil {
			return err
		}
		e := controlEvent{received: time.Now()}
		if json.Unmarshal(line, &e) != nil || !slices.Contains(rankedGames, e.Game) || (e.Type != "ready" && e.Type != "finish") {
			return errors.New("invalid hosted game event")
		}
		events <- e
	}
}

// The Worker also checks the day and age against its own clock.
func (s *rankedSession) expired(now time.Time) bool {
	return s.Day < now.UTC().Add(-time.Hour).Format(time.DateOnly)
}

func (s *rankedSession) start(ctx context.Context, game string) startMessage {
	msg := startMessage{Type: "start", Game: game, Mode: "practice"}
	a, seen := s.attempts[game]
	switch {
	case s.practice:
		msg.Message = "Rankings unavailable. Practice only."
		return msg
	case seen && a == nil:
		msg.Message = "Daily attempt already used. Practice only."
		return msg
	case s.expired(time.Now()) || (a != nil && !a.started.IsZero() && time.Since(a.started) >= time.Hour):
		msg.Message = "Competition day ended. Reconnect for today's puzzles."
		return msg
	case !seen:
		a = &rankedAttempt{startRequest: startRequest{
			sessionRequest: s.sessionRequest, Game: game, AttemptID: attemptUUID(), PuzzleVersion: 1,
		}}
		s.attempts[game] = a
	}
	if a.started.IsZero() {
		err := s.reserve(ctx, a.startRequest)
		if errors.Is(err, workerStatus(http.StatusConflict)) {
			s.attempts[game] = nil
			msg.Message = "Daily attempt already used. Practice only."
			return msg
		}
		if err != nil {
			msg.Mode = "error"
			msg.Message = "Could not reserve attempt. Retry or return home."
			return msg
		}
		a.started = time.Now()
	}
	msg.Mode, msg.AttemptID, msg.StartedAtMS = "ranked", a.AttemptID, a.started.UnixMilli()
	return msg
}

func (s *rankedSession) finish(e controlEvent) resultMessage {
	msg := resultMessage{Type: "result", Game: e.Game, AttemptID: e.AttemptID, Message: "Invalid attempt. Result not saved."}
	a := s.attempts[e.Game]
	if a == nil || a.started.IsZero() || a.AttemptID != e.AttemptID || (e.Status != "won" && e.Status != "lost") {
		return msg
	}
	if e.Game == "five" {
		if e.Guesses == nil || *e.Guesses < 1 || *e.Guesses > 6 {
			return msg
		}
		if e.Status == "lost" && *e.Guesses != 6 {
			return msg
		}
	} else if e.Guesses != nil || e.Status != "won" {
		return msg
	}

	// Consume the attempt before I/O. Never abandon an ambiguous save or
	// let another finish replace its outcome or include retry latency.
	s.attempts[e.Game] = nil
	elapsed := e.received.Sub(a.started)
	msg.ElapsedMS = max(1, elapsed.Milliseconds())
	if elapsed < 0 || elapsed >= time.Hour || s.expired(e.received) {
		msg.Message = "Attempt expired. Result not saved."
		return msg
	}
	// Allow the initial request and three retries even if the SSH client
	// leaves as soon as the puzzle is solved.
	ctx, cancel := context.WithTimeout(context.Background(), 13*time.Second)
	defer cancel()
	snap, err := s.save(ctx, finishRequest{
		startRequest: a.startRequest, Status: e.Status, ElapsedMS: &msg.ElapsedMS, Guesses: e.Guesses, Feedback: e.Feedback,
	})
	if err != nil {
		msg.Message = "Result not saved. Rankings unavailable."
		return msg
	}
	msg.Saved, msg.Snapshot, msg.Message = true, snap, ""
	return msg
}

// The SSH context may already be cancelled. Bound cleanup across all games,
// including reservations whose acknowledgement may have been lost.
func (s *rankedSession) abandon() {
	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()
	var wg sync.WaitGroup
	for _, a := range s.attempts {
		if a != nil {
			wg.Go(func() {
				s.save(ctx, finishRequest{startRequest: a.startRequest, Status: "abandoned"})
			})
		}
	}
	wg.Wait()
}
