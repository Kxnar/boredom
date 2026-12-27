package main

import (
	"context"
	"flag"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"net/netip"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"charm.land/ssh"
	gossh "golang.org/x/crypto/ssh"
	"golang.org/x/sys/unix"
)

func TestLimitFlags(t *testing.T) {
	parse := func(args ...string) (limits, error) {
		f := flag.NewFlagSet("test", flag.ContinueOnError)
		f.SetOutput(io.Discard)
		var l limits
		l.register(f)
		if err := f.Parse(args); err != nil {
			return l, err
		}
		return l, l.validate()
	}
	if l, err := parse(); err != nil || l != defaultLimits {
		t.Fatalf("defaults: %+v, %v", l, err)
	}
	l, err := parse("-max-sessions", "24", "-max-conns", "48", "-max-conns-per-ip", "0", "-idle-timeout", "5m", "-max-timeout", "2h")
	if err != nil || l != (limits{24, 48, 0, 5 * time.Minute, 2 * time.Hour}) {
		t.Fatalf("flags: %+v, %v", l, err)
	}
	for _, args := range []string{
		"-max-sessions=0", "-max-sessions=-1", "-max-conns=-1", "-max-conns-per-ip=-1",
		"-max-conns=11", "-idle-timeout=0", "-max-timeout=-1s",
	} {
		if _, err := parse(args); err == nil {
			t.Errorf("accepted %s", args)
		}
	}
	g := &gameServer{}
	mustSSH(t, g.configure(l))
	if cap(g.slots) != 24 || g.inputTimeout != l.idle || g.idleTimeout != l.idle || g.maxTimeout != l.max {
		t.Fatal("limits were not applied")
	}
}

func TestSourceNetwork(t *testing.T) {
	for _, pair := range [][2]string{
		{"192.0.2.1", "192.0.2.1/32"},
		{"::ffff:192.0.2.1", "192.0.2.1/32"}, // an IPv4 client of a dual-stack listener
		{"2001:db8:1:2:3:4:5:6", "2001:db8:1:2::/64"},
		{"2001:db8:1:2:ffff::", "2001:db8:1:2::/64"},
		{"fe80::1%eth0", "fe80::/64"},
	} {
		addr := net.TCPAddrFromAddrPort(netip.AddrPortFrom(netip.MustParseAddr(pair[0]), 1234))
		if got := sourceNetwork(addr); got != netip.MustParsePrefix(pair[1]) {
			t.Errorf("%s counted as %s", pair[0], got)
		}
	}
	if sourceNetwork(&net.UnixAddr{}) != (netip.Prefix{}) {
		t.Error("unexpected source for a non-TCP address")
	}
}

// openRaw connects without speaking SSH and reports whether the server
// answered with its version, as opposed to closing the connection.
func openRaw(t *testing.T, addr, source string) (net.Conn, bool) {
	t.Helper()
	d := net.Dialer{Timeout: 3 * time.Second, LocalAddr: &net.TCPAddr{IP: net.ParseIP(source)}}
	c, err := d.Dial("tcp", addr)
	mustSSH(t, err)
	t.Cleanup(func() { c.Close() })
	mustSSH(t, c.SetReadDeadline(time.Now().Add(3*time.Second)))
	b := make([]byte, 4)
	_, err = io.ReadFull(c, b)
	if err, ok := err.(net.Error); ok && err.Timeout() {
		t.Fatal("connection was neither served nor refused")
	}
	return c, err == nil && string(b) == "SSH-"
}

func (l *limitedListener) counts() (int, int) {
	l.mu.Lock()
	defer l.mu.Unlock()
	return l.total, len(l.byIP)
}

func (l *limitedListener) await(t *testing.T, want int) {
	t.Helper()
	for end := time.Now().Add(3 * time.Second); time.Now().Before(end); time.Sleep(5 * time.Millisecond) {
		if n, sources := l.counts(); n == want && (want > 0 || sources == 0) {
			return
		}
	}
	n, sources := l.counts()
	t.Fatalf("%d connections from %d sources still counted, want %d", n, sources, want)
}

func TestSSHConnectionLimits(t *testing.T) {
	for _, test := range []struct {
		name        string
		max, per    int
		sameAddress bool
	}{{"total", 3, 0, false}, {"per address", 0, 3, true}} {
		t.Run(test.name, func(t *testing.T) {
			a := startArcadeWithLimits(t, nil, 0, test.max, test.per)
			source := func(i int) string {
				if test.sameAddress {
					return "127.0.0.1"
				}
				return netip.AddrFrom4([4]byte{127, 0, 1, byte(i + 1)}).String()
			}
			var held []net.Conn
			for i := range 3 {
				c, ok := openRaw(t, a.addr, source(i))
				if !ok {
					t.Fatalf("refused connection %d", i+1)
				}
				held = append(held, c)
			}
			for range 5 {
				if _, ok := openRaw(t, a.addr, source(3)); ok {
					t.Fatal("exceeded the limit")
				}
			}
			a.listener.await(t, 3)
			if c, ok := openRaw(t, a.addr, "127.0.2.1"); ok != test.sameAddress {
				t.Fatalf("connection from another address served: %t", ok)
			} else {
				c.Close()
			}
			a.listener.await(t, 3)
			// Closing one frees exactly one place, and a real game fits in it.
			held[0].Close()
			a.listener.await(t, 2)
			client := a.connect(t)
			p := openProbe(t, client)
			p.ready(t)
			if _, ok := openRaw(t, a.addr, source(3)); ok {
				t.Fatal("a game did not count as a connection")
			}
			mustSSH(t, client.Close())
			p.cleaned(t)
			for _, c := range held {
				c.Close()
			}
			a.listener.await(t, 0)
		})
	}
}

type countedListener struct {
	net.Listener
	conns chan net.Conn
}

func (l countedListener) Accept() (net.Conn, error) {
	c, ok := <-l.conns
	if !ok {
		return nil, net.ErrClosed
	}
	return c, nil
}

func TestConnectionReleasedOnce(t *testing.T) {
	conns := make(chan net.Conn, 2)
	l := limitListener(countedListener{conns: conns}, limits{conns: 2})
	for range 2 {
		c, peer := net.Pipe()
		defer peer.Close()
		conns <- c
	}
	first, err := l.Accept()
	mustSSH(t, err)
	_, err = l.Accept()
	mustSSH(t, err)
	var wg sync.WaitGroup
	for range 8 {
		wg.Go(func() { first.Close() })
	}
	wg.Wait()
	if n, _ := l.counts(); n != 1 {
		t.Fatalf("%d connections counted after repeated closes", n)
	}
	close(conns)
	if _, err := l.Accept(); err != net.ErrClosed {
		t.Fatalf("listener error was hidden: %v", err)
	}
}

func TestSSHChannelLimit(t *testing.T) {
	a := startArcade(t, nil, 0)
	c := a.connect(t)
	var open []gossh.Channel
	for range maxChannels {
		ch, reqs, err := c.OpenChannel("session", nil)
		mustSSH(t, err)
		go gossh.DiscardRequests(reqs)
		open = append(open, ch)
	}
	if _, _, err := c.OpenChannel("session", nil); err == nil {
		t.Fatal("opened too many channels")
	} else if e, ok := err.(*gossh.OpenChannelError); !ok || e.Reason != gossh.ResourceShortage {
		t.Fatal(err)
	}
	// The limit is per connection, and closing a channel returns its place.
	openProbe(t, a.connect(t)).ready(t)
	mustSSH(t, open[0].Close())
	for end := time.Now().Add(3 * time.Second); ; time.Sleep(5 * time.Millisecond) {
		s, err := c.NewSession()
		if err == nil {
			s.Close()
			return
		}
		if time.Now().After(end) {
			t.Fatal("a closed channel was never released")
		}
	}
}

type fakeNewChannel struct {
	gossh.NewChannel
	requests chan *gossh.Request
}

func (f fakeNewChannel) Accept() (gossh.Channel, <-chan *gossh.Request, error) {
	return nil, f.requests, nil
}

// Without the done channel the first unread request blocks this goroutine,
// and with it every other channel on the connection.
func TestRequestsDrainAfterHandlerExits(t *testing.T) {
	requests := make(chan *gossh.Request)
	c := shellChannel{fakeNewChannel{requests: requests}, make(chan ssh.Window, 1), make(chan struct{})}
	_, allowed, err := c.Accept()
	mustSSH(t, err)
	requests <- &gossh.Request{Type: "shell"}
	if (<-allowed).Type != "shell" {
		t.Fatal("dropped a request while the session was live")
	}
	close(c.done)
	for range 20 {
		select {
		case requests <- &gossh.Request{Type: "shell"}:
		case <-time.After(time.Second):
			t.Fatal("request loop is stuck")
		}
	}
	close(requests)
	deadline := time.After(time.Second)
	for open := true; open; {
		select {
		case _, open = <-allowed: // the last request may still be on offer
		case <-deadline:
			t.Fatal("request loop did not exit")
		}
	}
}

func TestSSHChurnLeavesNoGoroutines(t *testing.T) {
	a := startArcade(t, nil, 0)
	for i := 0; i < cap(a.game.slots); i++ {
		a.game.acquire("")
	}
	churn := func() {
		c := a.connect(t)
		for range 3 {
			if openProbe(t, c).Wait() == nil {
				t.Fatal("accepted a session while full")
			}
		}
		ch, _, err := c.OpenChannel("session", nil) // never asks for a shell
		mustSSH(t, err)
		_ = ch
		mustSSH(t, c.Close())
	}
	churn()
	a.listener.await(t, 0)
	before := runtime.NumGoroutine()
	for range 10 {
		churn()
	}
	a.listener.await(t, 0)
	for i := 0; i < cap(a.game.slots); i++ {
		a.game.release("")
	}
	for end := time.Now().Add(3 * time.Second); runtime.NumGoroutine() > before+2; time.Sleep(10 * time.Millisecond) {
		if time.Now().After(end) {
			stacks := make([]byte, 64<<10)
			t.Fatalf("%d goroutines, started with %d\n%s", runtime.NumGoroutine(), before,
				stacks[:runtime.Stack(stacks, true)])
		}
	}
}

type keylessSession struct {
	ssh.Session
	stderr strings.Builder
	code   int
}

func (s *keylessSession) PublicKey() ssh.PublicKey { return nil }
func (s *keylessSession) Stderr() io.ReadWriter {
	return struct {
		io.Reader
		io.Writer
	}{nil, &s.stderr}
}
func (s *keylessSession) Exit(code int) error { s.code = code; return nil }
func (s *keylessSession) Close() error        { return nil }

func TestMissingPublicKey(t *testing.T) {
	g := &gameServer{rank: &ranking{}, players: map[string]bool{}}
	mustSSH(t, g.configure(defaultLimits))
	s := &keylessSession{}
	g.sessions(func(ssh.Session) { t.Error("played without a key") })(s)
	if s.code != 1 || !strings.Contains(s.stderr.String(), "public key") || len(g.slots) != 0 {
		t.Fatalf("exit %d, %q, %d slots used", s.code, s.stderr.String(), len(g.slots))
	}
}

func TestOversizedControlLine(t *testing.T) {
	const event = `{"type":"ready","game":"patches"}`
	pad := func(n int) string { return strings.Repeat(" ", n-len(event)-1) + event + "\n" }
	read := func(r io.Reader) (int, error) {
		events := make(chan controlEvent, 4)
		err := readControl(r, events)
		return len(events), err
	}
	if n, err := read(strings.NewReader(pad(maxControlLine) + event + "\n")); err != nil || n != 2 {
		t.Fatalf("line at the limit: %d events, %v", n, err)
	}
	if n, err := read(strings.NewReader(event + "\n" + pad(maxControlLine+1))); err == nil || n != 1 {
		t.Fatalf("line over the limit: %d events, %v", n, err)
	}
	// An endless line must be abandoned, not buffered.
	endless := &endlessReader{}
	if _, err := read(endless); err == nil || endless.read > 2*maxControlLine {
		t.Fatalf("read %d bytes of an endless line, %v", endless.read, err)
	}
	if n, err := read(strings.NewReader(event)); err == nil || n != 0 {
		t.Fatal("accepted a truncated event")
	}
}

type endlessReader struct{ read int }

func (r *endlessReader) Read(p []byte) (int, error) {
	r.read += len(p)
	for i := range p {
		p[i] = 'x'
	}
	return len(p), nil
}

func TestRankingReusesConnections(t *testing.T) {
	const players = 16
	var opened atomic.Int32
	var barrier sync.WaitGroup
	api := httptest.NewUnstartedServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
		// Hold every request until all have arrived, forcing one connection each.
		barrier.Done()
		barrier.Wait()
		w.WriteHeader(http.StatusConflict)
		io.WriteString(w, `{"error":"Attempt unavailable"}`)
	}))
	api.Config.ConnState = func(_ net.Conn, s http.ConnState) {
		if s == http.StateNew {
			opened.Add(1)
		}
	}
	api.Start()
	defer api.Close()
	rankingEnv(t, api.URL)
	r, err := newRanking()
	mustSSH(t, err)
	for range 3 {
		barrier.Add(players)
		var wg sync.WaitGroup
		for range players {
			wg.Go(func() {
				if err := r.reserve(context.Background(), startRequest{}); err != workerStatus(http.StatusConflict) {
					t.Error(err)
				}
			})
		}
		wg.Wait()
	}
	// A connection can miss the start of the next round by a moment. Without
	// the pool this is over 40.
	if n := opened.Load(); n < players || n > players*3/2 {
		t.Fatalf("opened %d connections for %d players", n, players)
	}
}

func TestSecretsHiddenFromSameUser(t *testing.T) {
	if os.Geteuid() == 0 {
		t.Skip("root can read every process")
	}
	path := filepath.Join("/proc", "self", "environ")
	target, err := filepath.EvalSymlinks(path)
	mustSSH(t, err)
	mustSSH(t, exec.Command("cat", target).Run())
	mustSSH(t, protectSecrets())
	defer unix.Prctl(unix.PR_SET_DUMPABLE, 1, 0, 0, 0)
	if out, err := exec.Command("cat", target).Output(); err == nil || len(out) > 0 {
		t.Fatal("a child of the same user read the server's environment")
	}
	// Children are ordinary processes again after exec.
	mustSSH(t, exec.Command("cat", "/proc/self/environ").Run())
}

func TestConnectionChurnBudget(t *testing.T) {
	l := limitListener(nil, defaultLimits)
	source := netip.MustParsePrefix("127.0.0.1/32")
	now := time.Now()
	for range 32 {
		if !l.admitAt(source, now) {
			t.Fatal("normal reconnect burst refused")
		}
		l.release(source)
	}
	if l.admitAt(source, now) {
		t.Fatal("connection churn was not bounded")
	}
	if !l.admitAt(netip.MustParsePrefix("127.0.0.2/32"), now) {
		t.Fatal("unrelated client lost its allowance")
	}
	if !l.admitAt(source, now.Add(time.Second/4)) {
		t.Fatal("source did not refill")
	}
	if !l.admitAt(source, now.Add(10*time.Second)) || len(l.nextByIP) != 1 {
		t.Fatal("expired budgets retained")
	}
}

func TestGlobalConnectionBudget(t *testing.T) {
	l := limitListener(nil, defaultLimits)
	now := time.Now()
	for i := range 128 {
		addr := netip.PrefixFrom(netip.AddrFrom4([4]byte{127, 0, 0, byte(i + 1)}), 32)
		if !l.admitAt(addr, now) {
			t.Fatal("burst refused early")
		}
		l.release(addr)
	}
	source := netip.MustParsePrefix("127.0.0.200/32")
	if l.admitAt(source, now) || !l.admitAt(source, now.Add(time.Second/16)) {
		t.Fatal("wrong global refill")
	}
}
