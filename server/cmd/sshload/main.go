// Command sshload drives a local boredom SSH server with real SSH clients.
//
// Every virtual player has its own Ed25519 key, PTY and terminal session. All
// players in a round connect at once, wait until each has reached the same
// screen, are measured together, then quit. The generator only accepts
// loopback targets.
package main

import (
	"bytes"
	"crypto/ed25519"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"log"
	"maps"
	"math"
	"net"
	"net/netip"
	"os"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"

	gossh "golang.org/x/crypto/ssh"
)

type options struct {
	Addr        string        `json:"addr"`
	ServerPID   int           `json:"-"`
	Concurrency int           `json:"concurrency"`
	Rounds      int           `json:"rounds"`
	OpenGame    string        `json:"open_game,omitempty"`
	Hold        time.Duration `json:"-"`
	Timeout     time.Duration `json:"-"`
	SourceIPs   int           `json:"source_ips"`
	Abrupt      bool          `json:"abrupt,omitempty"`
	ReadDelay   time.Duration `json:"read_delay_ns,omitempty"`
	HoldMS      float64       `json:"hold_ms"`
	Flood       int           `json:"flood,omitempty"`

	source netip.Addr
	port   int
}

// A connection the server closed before completing the SSH handshake is
// counted separately from a session it rejected with a message.
const (
	accepted = "accepted"
	rejected = "rejected"
	refused  = "refused"
	errored  = "errored"
)

type player struct {
	outcome string
	mode    string // how the opened game is scored
	err     error

	handshake, dashboard, login, game, quit time.Duration
}

var ansi = regexp.MustCompile(`\x1b(?:\[[0-9:;<=>?]*[ -/]*[@-~]|[()][A-Z0-9]|[=>78])`)

// screen accumulates terminal output. The game redraws whole rows, so a
// phrase within one row is always contiguous once escapes are removed.
type screen struct {
	mu    sync.Mutex
	cond  *sync.Cond
	delay time.Duration
	raw   bytes.Buffer
	eof   bool
}

func newScreen() *screen {
	s := &screen{}
	s.cond = sync.NewCond(&s.mu)
	return s
}

func (s *screen) Write(p []byte) (int, error) {
	// Delay consumption, including the first frame. The SSH transport can
	// still buffer data up to its receive window.
	time.Sleep(s.delay)
	s.mu.Lock()
	defer s.mu.Unlock()
	s.raw.Write(p)
	s.cond.Broadcast()
	return len(p), nil
}

func (s *screen) finish() {
	s.mu.Lock()
	s.eof = true
	s.mu.Unlock()
	s.cond.Broadcast()
}

func (s *screen) clear() {
	s.mu.Lock()
	s.raw.Reset()
	s.mu.Unlock()
}

func (s *screen) text() string {
	return string(ansi.ReplaceAll(s.raw.Bytes(), nil))
}

// wait returns the first of the given phrases to appear.
func (s *screen) wait(timeout time.Duration, phrases ...string) (string, error) {
	expired := false
	timer := time.AfterFunc(timeout, func() {
		s.mu.Lock()
		expired = true
		s.mu.Unlock()
		s.cond.Broadcast()
	})
	defer timer.Stop()
	s.mu.Lock()
	defer s.mu.Unlock()
	for {
		text := s.text()
		for _, p := range phrases {
			if strings.Contains(text, p) {
				return p, nil
			}
		}
		tail := strings.TrimSpace(text)
		tail = tail[max(0, len(tail)-160):]
		if s.eof {
			return "", fmt.Errorf("session ended early: %q", tail)
		}
		if expired {
			return "", fmt.Errorf("timed out waiting for %q: %q", phrases, tail)
		}
		s.cond.Wait()
	}
}

func (o *options) dial(n int) (net.Conn, error) {
	d := net.Dialer{Timeout: o.Timeout}
	if o.SourceIPs > 1 {
		// Linux accepts any 127.0.0.0/8 address as a loopback source, so
		// per-address limits can be tested without leaving the machine.
		ip := o.source.As4()
		ip[3] += byte(n % o.SourceIPs)
		d.LocalAddr = &net.TCPAddr{IP: ip[:]}
	}
	return d.Dial("tcp", o.Addr)
}

func closedByServer(err error) bool {
	return errors.Is(err, io.EOF) || errors.Is(err, io.ErrUnexpectedEOF) ||
		errors.Is(err, syscall.ECONNRESET) || errors.Is(err, syscall.EPIPE)
}

func (o *options) play(n int, ready func(), release <-chan struct{}) (p player) {
	var once sync.Once
	arrive := func() { once.Do(ready) }
	defer arrive()
	fail := func(err error) player {
		p.outcome, p.err = errored, err
		return p
	}

	_, private, err := ed25519.GenerateKey(nil)
	if err != nil {
		return fail(err)
	}
	signer, err := gossh.NewSignerFromKey(private)
	if err != nil {
		return fail(err)
	}
	began := time.Now()
	raw, err := o.dial(n)
	if err != nil {
		return fail(err)
	}
	defer raw.Close()
	_ = raw.SetDeadline(began.Add(o.Timeout))
	conn, chans, reqs, err := gossh.NewClientConn(raw, o.Addr, &gossh.ClientConfig{
		User: "load", Auth: []gossh.AuthMethod{gossh.PublicKeys(signer)},
		// Loopback only, against a server this harness has just started.
		HostKeyCallback: gossh.InsecureIgnoreHostKey(),
	})
	if err != nil {
		p.outcome, p.err = errored, err
		if closedByServer(err) {
			p.outcome = refused
		}
		return p
	}
	_ = raw.SetDeadline(time.Now().Add(4*o.Timeout + o.Hold))
	p.handshake = time.Since(began)
	client := gossh.NewClient(conn, chans, reqs)
	defer client.Close()

	session, err := client.NewSession()
	if err != nil {
		return fail(err)
	}
	view := newScreen()
	view.delay = o.ReadDelay
	session.Stdout, session.Stderr = view, view
	keys, err := session.StdinPipe()
	if err != nil {
		return fail(err)
	}
	if err := session.RequestPty("xterm-256color", 24, 80, gossh.TerminalModes{}); err != nil {
		return fail(err)
	}
	launched := time.Now()
	if err := session.Shell(); err != nil {
		return fail(err)
	}
	done := make(chan error, 1)
	go func() {
		done <- session.Wait()
		view.finish()
	}()

	const full = "arcade is full"
	seen, err := view.wait(o.Timeout, "Daily", "Binairo+", full)
	if err != nil {
		return fail(err)
	}
	if seen == full {
		p.outcome = rejected
		return p
	}
	p.dashboard, p.login = time.Since(launched), time.Since(began)

	if o.OpenGame != "" {
		view.clear()
		pressed := time.Now()
		if _, err := io.WriteString(keys, o.OpenGame); err != nil {
			return fail(err)
		}
		// Without a ranking service the server runs the offline game, whose
		// footer shows the puzzle's seed instead of a mode.
		modes := map[string]string{"· Ranked ·": "ranked", "· Practice ·": "practice", "# seed ·": "offline"}
		seen, err := view.wait(o.Timeout, slices.Collect(maps.Keys(modes))...)
		if err != nil {
			return fail(err)
		}
		p.game = time.Since(pressed)
		p.mode = modes[seen]
	}

	arrive()
	<-release
	if o.Abrupt {
		// Simulate a lost client. There is no clean exit latency to report.
		if err := raw.Close(); err != nil {
			return fail(err)
		}
		p.outcome = accepted
		return p
	}
	pressed := time.Now()
	if _, err := io.WriteString(keys, "\x03"); err != nil {
		return fail(err)
	}
	select {
	case err := <-done:
		if err != nil {
			return fail(fmt.Errorf("unclean exit: %w", err))
		}
	case <-time.After(o.Timeout):
		return fail(errors.New("session did not close after Ctrl-C"))
	}
	p.quit = time.Since(pressed)
	p.outcome = accepted
	return p
}

type summary struct {
	N    int     `json:"n"`
	Min  float64 `json:"min"`
	P50  float64 `json:"p50"`
	P95  float64 `json:"p95"`
	P99  float64 `json:"p99"`
	Max  float64 `json:"max"`
	Mean float64 `json:"mean"`
}

// Nearest-rank percentiles, in milliseconds. With few samples the high
// percentiles are simply the maximum, so always read them next to N.
func summarize(values []time.Duration) *summary {
	if len(values) == 0 {
		return nil
	}
	v := slices.Clone(values)
	slices.Sort(v)
	ms := func(d time.Duration) float64 { return math.Round(float64(d.Microseconds())/10) / 100 }
	at := func(q float64) float64 { return ms(v[max(0, int(math.Ceil(q*float64(len(v))))-1)]) }
	var sum time.Duration
	for _, d := range v {
		sum += d
	}
	return &summary{len(v), ms(v[0]), at(.5), at(.95), at(.99), ms(v[len(v)-1]), ms(sum / time.Duration(len(v)))}
}

type roundReport struct {
	Peak *resources `json:"peak,omitempty"`
	// Mean cores busy in the server and its children from the first dial
	// until every player was ready.
	Cores   float64 `json:"cores_busy,omitempty"`
	CPU     float64 `json:"cpu_seconds,omitempty"`
	ReadyMS float64 `json:"all_ready_ms"`
}

type floodReport struct {
	Opened     int        `json:"opened"`
	Held       int        `json:"held_without_authenticating"`
	Closed     int        `json:"closed_by_server"`
	Resources  *resources `json:"server_while_held,omitempty"`
	Bystander  string     `json:"player_during_flood"`
	Bystander2 string     `json:"player_after_flood"`
}

type report struct {
	Options   options             `json:"options"`
	Outcomes  map[string]int      `json:"outcomes"`
	Modes     map[string]int      `json:"game_modes,omitempty"`
	Latency   map[string]*summary `json:"latency_ms"`
	Rounds    []roundReport       `json:"rounds"`
	Before    *resources          `json:"before,omitempty"`
	Peak      *resources          `json:"peak,omitempty"`
	AfterIdle *resources          `json:"after_drain,omitempty"`
	DrainMS   float64             `json:"drain_ms,omitempty"`
	LeakedFDs *int                `json:"leaked_fds,omitempty"`
	LeakedPID *int                `json:"leaked_processes,omitempty"`
	Flood     *floodReport        `json:"flood,omitempty"`
	Errors    []string            `json:"errors,omitempty"`
}

func millis(d time.Duration) float64 { return float64(d.Microseconds()) / 1000 }

func (o *options) round() ([]player, roundReport, error) {
	var before, peak resources
	var err error
	if o.ServerPID > 0 {
		if before, err = sample(o.ServerPID, o.port); err != nil {
			return nil, roundReport{}, err
		}
	}
	players := make([]player, o.Concurrency)
	release := make(chan struct{})
	var arrived, finished sync.WaitGroup
	arrived.Add(o.Concurrency)
	began := time.Now()
	for i := range players {
		finished.Go(func() { players[i] = o.play(i, arrived.Done, release) })
	}
	arrived.Wait()
	r := roundReport{ReadyMS: millis(time.Since(began))}
	if o.ServerPID > 0 {
		elapsed := time.Since(began).Seconds()
		if peak, err = sample(o.ServerPID, o.port); err == nil {
			r.CPU = float64(peak.cpu-before.cpu) / clockTicks
			r.Cores = r.CPU / elapsed
		}
	}
	time.Sleep(o.Hold)
	if o.ServerPID > 0 && err == nil {
		// Memory is read after the hold, once start-up work has settled.
		peak, err = sample(o.ServerPID, o.port)
		r.Peak = &peak
	}
	close(release)
	finished.Wait()
	return players, r, err
}

// flood holds TCP connections that never authenticate, then checks whether
// an ordinary player at another address can still get in.
func (o *options) flood() (*floodReport, error) {
	r := &floodReport{Opened: o.Flood}
	var mu sync.Mutex
	var held []net.Conn
	var wg sync.WaitGroup
	for i := range o.Flood {
		wg.Go(func() {
			c, err := o.dial(i)
			if err == nil {
				// A live server sends its version banner straight away.
				_ = c.SetReadDeadline(time.Now().Add(3 * time.Second))
				_, err = c.Read(make([]byte, 64))
			}
			mu.Lock()
			defer mu.Unlock()
			if err != nil {
				r.Closed++
				if c != nil {
					c.Close()
				}
				return
			}
			r.Held++
			held = append(held, c)
		})
	}
	wg.Wait()
	var err error
	if o.ServerPID > 0 {
		var res resources
		if res, err = sample(o.ServerPID, o.port); err == nil {
			r.Resources = &res
		}
	}
	bystander := func() string {
		one := *o
		one.OpenGame, one.Timeout, one.SourceIPs = "", 5*time.Second, 2
		one.source = netip.AddrFrom4([4]byte{127, 9, 9, 9})
		now := make(chan struct{})
		close(now)
		return one.play(0, func() {}, now).outcome
	}
	r.Bystander = bystander()
	for _, c := range held {
		c.Close()
	}
	time.Sleep(200 * time.Millisecond)
	r.Bystander2 = bystander()
	return r, err
}

func run(o options) (*report, error) {
	rep := &report{Options: o, Outcomes: map[string]int{}, Latency: map[string]*summary{}}
	if o.ServerPID > 0 {
		before, err := sample(o.ServerPID, o.port)
		if err != nil {
			return nil, err
		}
		rep.Before = &before
	}
	if o.Flood > 0 {
		var err error
		if rep.Flood, err = o.flood(); err != nil {
			return nil, err
		}
	}
	var good []player
	seen := map[string]bool{}
	for range o.Rounds {
		players, r, err := o.round()
		if err != nil {
			return nil, err
		}
		rep.Rounds = append(rep.Rounds, r)
		if r.Peak != nil && (rep.Peak == nil || r.Peak.Total.PSS > rep.Peak.Total.PSS) {
			rep.Peak = r.Peak
		}
		for _, p := range players {
			rep.Outcomes[p.outcome]++
			if p.outcome == accepted {
				good = append(good, p)
			}
			if p.mode != "" {
				if rep.Modes == nil {
					rep.Modes = map[string]int{}
				}
				rep.Modes[p.mode]++
			}
			if p.err != nil && !seen[p.err.Error()] && len(seen) < 8 {
				seen[p.err.Error()] = true
				rep.Errors = append(rep.Errors, p.outcome+": "+p.err.Error())
			}
		}
	}
	add := func(name string, pick func(player) time.Duration) {
		var v []time.Duration
		for _, p := range good {
			if d := pick(p); d > 0 {
				v = append(v, d)
			}
		}
		if s := summarize(v); s != nil {
			rep.Latency[name] = s
		}
	}
	add("handshake", func(p player) time.Duration { return p.handshake })
	add("dashboard", func(p player) time.Duration { return p.dashboard })
	add("connect_to_dashboard", func(p player) time.Duration { return p.login })
	add("open_game", func(p player) time.Duration { return p.game })
	add("disconnect", func(p player) time.Duration { return p.quit })

	if o.ServerPID > 0 {
		began := time.Now()
		for {
			after, err := sample(o.ServerPID, o.port)
			if err != nil {
				return nil, err
			}
			// Leave out pooled API connections, which idle by design.
			fds := (after.FDs.Total - after.FDs.Outbound) - (rep.Before.FDs.Total - rep.Before.FDs.Outbound)
			pids := after.Processes + after.Others - rep.Before.Processes - rep.Before.Others
			rep.AfterIdle, rep.LeakedFDs, rep.LeakedPID = &after, &fds, &pids
			if (fds <= 0 && pids <= 0) || time.Since(began) > 5*time.Second {
				rep.DrainMS = millis(time.Since(began))
				break
			}
			time.Sleep(20 * time.Millisecond)
		}
	}
	return rep, nil
}

func (r *report) print(w io.Writer) {
	fmt.Fprintf(w, "concurrency %d x %d rounds: %v", r.Options.Concurrency, r.Options.Rounds, r.Outcomes)
	if r.Modes != nil {
		fmt.Fprintf(w, ", games %v", r.Modes)
	}
	fmt.Fprintln(w)
	for _, name := range []string{"handshake", "dashboard", "connect_to_dashboard", "open_game", "disconnect"} {
		if s := r.Latency[name]; s != nil {
			fmt.Fprintf(w, "  %-21s n=%-4d p50 %8.1f  p95 %8.1f  p99 %8.1f  max %8.1f ms\n", name, s.N, s.P50, s.P95, s.P99, s.Max)
		}
	}
	if p := r.Peak; p != nil {
		fmt.Fprintf(w, "  peak   %d python, RSS %.1f MiB, PSS %.1f MiB (server %.1f), %d server FDs (%d API), %d tasks\n",
			p.Processes, p.Total.RSS, p.Total.PSS, p.Server.PSS, p.FDs.Total, p.FDs.Outbound, p.Tasks)
	}
	if a := r.AfterIdle; a != nil {
		fmt.Fprintf(w, "  drained in %.0f ms: %d python, PSS %.1f MiB, %d server FDs, leaked %d FDs and %d processes\n",
			r.DrainMS, a.Processes, a.Total.PSS, a.FDs.Total, *r.LeakedFDs, *r.LeakedPID)
	}
	if f := r.Flood; f != nil {
		fmt.Fprintf(w, "  flood  %d opened, %d held, %d closed by the server; player during: %s, after: %s\n",
			f.Opened, f.Held, f.Closed, f.Bystander, f.Bystander2)
	}
	for _, e := range r.Errors {
		fmt.Fprintln(w, "  "+e)
	}
}

func main() {
	log.SetFlags(0)
	log.SetPrefix("sshload: ")
	var o options
	source := flag.String("source", "127.0.0.1", "first loopback source address")
	asJSON := flag.Bool("json", false, "print a JSON report")
	flag.StringVar(&o.Addr, "addr", "127.0.0.1:2222", "loopback SSH address to test")
	flag.IntVar(&o.ServerPID, "server-pid", 0, "server process to sample through /proc")
	flag.IntVar(&o.Concurrency, "concurrency", 1, "simultaneous players in each round")
	flag.IntVar(&o.Rounds, "rounds", 1, "rounds to run")
	flag.StringVar(&o.OpenGame, "open-game", "", "home screen key of a game to open, for example 7 for Five")
	flag.DurationVar(&o.Hold, "hold", 300*time.Millisecond, "time to hold every session open before sampling memory")
	flag.DurationVar(&o.Timeout, "timeout", 30*time.Second, "limit for each step")
	flag.IntVar(&o.SourceIPs, "source-ips", 1, "spread clients over this many loopback addresses")
	flag.IntVar(&o.Flood, "flood", 0, "first hold this many unauthenticated TCP connections")
	flag.BoolVar(&o.Abrupt, "abrupt", false, "close the TCP stream instead of quitting")
	flag.DurationVar(&o.ReadDelay, "read-delay", 0, "pause before consuming each terminal output chunk")
	flag.Parse()
	if o.Hold < 0 || o.ReadDelay < 0 || o.Timeout <= 0 {
		log.Fatal("invalid duration")
	}
	o.HoldMS = millis(o.Hold)

	host, port, err := net.SplitHostPort(o.Addr)
	if err != nil {
		log.Fatal(err)
	}
	ip, err := netip.ParseAddr(host)
	if err != nil || !ip.IsLoopback() {
		log.Fatal("only literal loopback addresses can be tested")
	}
	if o.port, err = strconv.Atoi(port); err != nil {
		log.Fatal(err)
	}
	if o.source, err = netip.ParseAddr(*source); err != nil || !o.source.Is4() || !o.source.IsLoopback() {
		log.Fatal("-source must be an IPv4 loopback address")
	}
	if o.Concurrency < 1 || o.Concurrency > 64 || o.Rounds < 0 || o.Flood < 0 || o.Flood > 1024 {
		log.Fatal("concurrency must be 1-64, rounds at least 0 and flood 0-1024")
	}
	if last := int(o.source.As4()[3]) + o.SourceIPs - 1; o.SourceIPs < 1 || last > 254 {
		log.Fatal("source addresses must stay within one /24")
	}

	rep, err := run(o)
	if err != nil {
		log.Fatal(err)
	}
	if *asJSON {
		enc := json.NewEncoder(os.Stdout)
		enc.SetIndent("", "  ")
		err = enc.Encode(rep)
	} else {
		rep.print(os.Stdout)
	}
	if err != nil {
		log.Fatal(err)
	}
	if rep.failed() {
		os.Exit(1)
	}
}

func (r *report) failed() bool {
	return r.Outcomes[errored] > 0 ||
		(r.Options.Rounds > 0 && r.Outcomes[accepted] == 0) ||
		(r.LeakedFDs != nil && *r.LeakedFDs > 0) ||
		(r.LeakedPID != nil && *r.LeakedPID > 0)
}
