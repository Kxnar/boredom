package main

import (
	"bufio"
	"context"
	"encoding/json"
	"fmt"
	"net"
	"net/http"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

type shortControl struct{ net.Conn }

func (c shortControl) Write(b []byte) (int, error) {
	return c.Conn.Write(b[:min(len(b), 37)])
}

type gamePipe struct {
	net.Conn
	reader *bufio.Reader
	cancel context.CancelFunc
	done   chan struct{}
	init   initMessage
}

func openGamePipe(t *testing.T, r *ranking) *gamePipe {
	t.Helper()
	parent, child := net.Pipe()
	ctx, cancel := context.WithCancel(t.Context())
	p := &gamePipe{Conn: child, reader: bufio.NewReader(child), cancel: cancel, done: make(chan struct{})}
	child.SetDeadline(time.Now().Add(5 * time.Second))
	go func() {
		defer close(p.done)
		defer parent.Close()
		r.serve(ctx, r.playerID([]byte("ssh-public-key")), shortControl{parent})
	}()
	t.Cleanup(func() {
		child.Close()
		cancel()
		select {
		case <-p.done:
		case <-time.After(5 * time.Second):
			t.Error("ranking session failed to shut down")
		}
	})
	p.read(t, &p.init)
	if p.init.Type != "init" || len(p.init.Seed) != 24 {
		t.Fatalf("bad init: %+v", p.init)
	}
	return p
}

func (p *gamePipe) read(t *testing.T, out any) {
	t.Helper()
	line, err := p.reader.ReadBytes('\n')
	if err != nil {
		t.Fatal(err)
	}
	if err := json.Unmarshal(line, out); err != nil {
		t.Fatal(err)
	}
}

func (p *gamePipe) ready(t *testing.T, game, mode string) startMessage {
	t.Helper()
	line := fmt.Sprintf(`{"type":"ready","game":%q}`+"\n", game)
	for _, part := range []string{line[:8], line[8:]} {
		if _, err := p.Write([]byte(part)); err != nil {
			t.Fatal(err)
		}
	}
	var msg startMessage
	p.read(t, &msg)
	if msg.Type != "start" || msg.Game != game || msg.Mode != mode {
		t.Fatalf("unexpected start: %+v", msg)
	}
	if mode == "ranked" {
		if !uuidV4.MatchString(msg.AttemptID) || msg.StartedAtMS <= 0 {
			t.Fatalf("invalid ranked start: %+v", msg)
		}
	} else if msg.AttemptID != "" || msg.StartedAtMS != 0 || msg.Message == "" {
		t.Fatalf("unexpected authorization: %+v", msg)
	}
	return msg
}

func (p *gamePipe) finish(t *testing.T, start startMessage, status string, guesses any) {
	t.Helper()
	err := sendControl(p, map[string]any{
		"type": "finish", "game": start.Game, "attempt_id": start.AttemptID,
		"status": status, "guesses": guesses, "elapsed_ms": 999999,
	})
	if err != nil {
		t.Fatal(err)
	}
}

func TestFiveFeedback(t *testing.T) {
	r := fakeRanking(t, func(w http.ResponseWriter, path string, req finishRequest) {
		if path == "/v1/attempts/start" {
			json.NewEncoder(w).Encode(map[string]string{"attempt_id": req.AttemptID})
			return
		}
		if path == "/v1/attempts/finish" && req.Feedback != "0012022222" {
			t.Errorf("wrong tile colours: %q", req.Feedback)
		}
		writeSnapshot(w, req.Day)
	})
	pipe := openGamePipe(t, r)
	start := pipe.ready(t, "five", "ranked")
	if err := sendControl(pipe, map[string]any{
		"type": "finish", "game": "five", "attempt_id": start.AttemptID,
		"status": "won", "guesses": 2, "feedback": "0012022222",
	}); err != nil {
		t.Fatal(err)
	}
	var result resultMessage
	pipe.read(t, &result)
	if !result.Saved {
		t.Fatal(result.Message)
	}
}

func TestInitOutageIsFreshPracticeOnly(t *testing.T) {
	var calls atomic.Int32
	r := fakeRanking(t, func(w http.ResponseWriter, path string, req finishRequest) {
		if path != "/v1/session" {
			t.Errorf("practice contacted %s", path)
		}
		if calls.Add(1) == 1 {
			w.WriteHeader(http.StatusServiceUnavailable)
		} else {
			writeSnapshot(w, "2001-01-01")
		}
	})
	var previous string
	for range 2 {
		p := openGamePipe(t, r)
		if p.init.Snapshot != nil || p.init.Seed == r.dailySeed(p.init.Day) || p.init.Seed == previous {
			t.Fatalf("invalid practice init: %+v", p.init)
		}
		previous = p.init.Seed
		p.ready(t, "five", "practice")
		p.ready(t, "binary", "practice")
	}
}

func TestReservationRetryAndDisconnect(t *testing.T) {
	starts := make(chan startRequest, 4)
	abandoned := make(chan finishRequest, 2)
	var tries atomic.Int32
	r := fakeRanking(t, func(w http.ResponseWriter, path string, req finishRequest) {
		switch path {
		case "/v1/session":
			writeSnapshot(w, req.Day)
		case "/v1/attempts/start":
			starts <- req.startRequest
			switch tries.Add(1) {
			case 1:
				w.WriteHeader(http.StatusConflict)
			case 2:
				<-time.After(150 * time.Millisecond)
			default:
				fmt.Fprintf(w, `{"attempt_id":%q}`, req.AttemptID)
			}
		case "/v1/attempts/finish":
			abandoned <- req
			writeSnapshot(w, req.Day)
		}
	})
	r.client.Timeout = 75 * time.Millisecond
	p := openGamePipe(t, r)
	p.ready(t, "crowns", "practice") // in the snapshot
	p.ready(t, "binary", "practice") // 409
	p.ready(t, "circuit", "error")   // timed out after a possible commit
	start := p.ready(t, "circuit", "ranked")
	if p.ready(t, "circuit", "ranked") != start {
		t.Fatal("reopening an active game reset the clock")
	}
	if len(starts) != 3 || (<-starts).Game != "binary" {
		t.Fatal("wrong reservations")
	}
	first, retry := <-starts, <-starts
	if first != retry || first.AttemptID != start.AttemptID || first.Day != p.init.Day || first.PlayerID != r.playerID([]byte("ssh-public-key")) {
		t.Fatal("retry changed the attempt")
	}
	p.cancel()
	<-p.done
	if len(abandoned) != 1 {
		t.Fatalf("abandoned %d games", len(abandoned))
	}
	if got := <-abandoned; got.Status != "abandoned" || got.startRequest != first || got.ElapsedMS != nil || got.Guesses != nil {
		t.Fatalf("wrong abandonment: %+v", got)
	}
}

func TestClockAndQueuedFinishSurviveDisconnect(t *testing.T) {
	release := make(chan struct{})
	finishes := make(chan finishRequest, 4)
	var authorized atomic.Int64
	r := fakeRanking(t, func(w http.ResponseWriter, path string, req finishRequest) {
		switch path {
		case "/v1/attempts/start":
			authorized.Store(time.Now().UnixMilli())
			fmt.Fprintf(w, `{"attempt_id":%q}`, req.AttemptID)
			return
		case "/v1/attempts/finish":
			finishes <- req
			if req.Game == "binary" {
				select {
				case <-release:
				case <-time.After(2 * time.Second):
					t.Error("blocked saving the first game")
				}
			}
		}
		writeSnapshot(w, req.Day)
	})
	p := openGamePipe(t, r)
	if p.init.Seed != r.dailySeed(p.init.Day) || p.init.Snapshot == nil || len(p.init.Snapshot.Boards) != 8 || p.init.Snapshot.Stats.Won != 1 {
		t.Fatalf("wrong snapshot: %+v", p.init)
	}
	binary := p.ready(t, "binary", "ranked")
	if binary.StartedAtMS < authorized.Load() {
		t.Fatal("clock started before reservation")
	}
	five := p.ready(t, "five", "ranked")
	time.Sleep(20 * time.Millisecond)
	p.finish(t, binary, "won", nil)
	p.finish(t, five, "lost", 6)
	p.Close()
	p.cancel()
	time.Sleep(60 * time.Millisecond)
	beforeRelease := time.Now().UnixMilli()
	close(release)
	<-p.done
	if len(finishes) != 2 {
		t.Fatalf("got %d finishes", len(finishes))
	}
	for _, start := range []startMessage{binary, five} {
		got := <-finishes
		if got.AttemptID != start.AttemptID || got.ElapsedMS == nil || *got.ElapsedMS < 20 || *got.ElapsedMS >= beforeRelease-start.StartedAtMS {
			t.Fatalf("finish not timed at receipt: %+v", got)
		}
		if start.Game == "five" && (got.Status != "lost" || got.Guesses == nil || *got.Guesses != 6) {
			t.Fatalf("invalid Five loss: %+v", got)
		}
	}
}

func TestFinishRetries(t *testing.T) {
	for _, success := range []bool{true, false} {
		t.Run(fmt.Sprintf("saved=%t", success), func(t *testing.T) {
			var calls atomic.Int32
			finishes := make(chan string, 5)
			r := fakeRanking(t, func(w http.ResponseWriter, path string, req finishRequest) {
				switch path {
				case "/v1/attempts/start":
					fmt.Fprintf(w, `{"attempt_id":%q}`, req.AttemptID)
					return
				case "/v1/attempts/finish":
					data, _ := json.Marshal(req)
					finishes <- string(data)
					if calls.Add(1) < 4 || !success {
						w.WriteHeader(503)
						return
					}
				}
				writeSnapshot(w, req.Day)
			})
			p := openGamePipe(t, r)
			start := p.ready(t, "sudoku", "ranked")
			p.finish(t, start, "won", nil)
			var result resultMessage
			p.read(t, &result)
			if result.Type != "result" || result.Game != start.Game || result.AttemptID != start.AttemptID || result.ElapsedMS < 1 || result.Saved != success {
				t.Fatalf("invalid result: %+v", result)
			}
			if success {
				if result.Snapshot == nil || result.Snapshot.Boards["overall"].Me.Rank != 1 || result.Snapshot.Stats.Games["crowns"].BestMS == nil {
					t.Fatal("missing updated board or stats")
				}
			} else if result.Snapshot != nil || !strings.Contains(result.Message, "not saved") {
				t.Fatal("missing warning for unsaved score")
			}
			p.finish(t, start, "won", nil)
			var duplicate resultMessage
			p.read(t, &duplicate)
			if duplicate.Saved {
				t.Fatal("accepted a duplicate finish")
			}
			p.ready(t, "sudoku", "practice")
			p.Close()
			<-p.done
			if len(finishes) != 4 {
				t.Fatalf("expected 4 submissions, got %d", len(finishes))
			}
			first := <-finishes
			for range 3 {
				if <-finishes != first {
					t.Fatal("retry changed the result")
				}
			}
		})
	}
}

func TestOutcomeAndAgeChecks(t *testing.T) {
	now := time.Date(2026, 12, 16, 0, 59, 59, 0, time.UTC)
	s := rankedSession{sessionRequest: sessionRequest{Day: "2026-12-15"}, attempts: map[string]*rankedAttempt{}}
	if s.expired(now) || !s.expired(now.Add(time.Second)) {
		t.Fatal("incorrect midnight grace period")
	}
	a := &rankedAttempt{startRequest: startRequest{AttemptID: "reserved"}, started: now.Add(-time.Minute)}
	s.attempts["five"], s.attempts["fusion"] = a, a
	for _, event := range []controlEvent{
		{Game: "five", Status: "won"},
		{Game: "five", Status: "lost", Guesses: new(5)},
		{Game: "five", Status: "won", Guesses: new(7)},
		{Game: "fusion", Status: "lost"},
		{Game: "fusion", Status: "won", Guesses: new(1)},
		{Game: "fusion", Status: "abandoned"},
	} {
		event.AttemptID, event.received = a.AttemptID, now
		if s.finish(event).Saved || s.attempts[event.Game] == nil {
			t.Fatal("invalid result consumed attempt")
		}
	}
	a.started = now.Add(-time.Hour)
	if got := s.finish(controlEvent{Game: "fusion", Status: "won", AttemptID: a.AttemptID, received: now}); got.Saved || !strings.Contains(got.Message, "expired") {
		t.Fatalf("stale attempt: %+v", got)
	}
}

func TestLongControlLine(t *testing.T) {
	events := make(chan controlEvent, 1)
	if err := readControl(strings.NewReader(strings.Repeat(" ", 70000)+"{\"type\":\"ready\",\"game\":\"patches\"}\n"), events); err != nil || len(events) != 1 {
		t.Fatalf("long control line: %v", err)
	}
}
