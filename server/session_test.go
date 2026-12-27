package main

import (
	"bufio"
	"crypto/ed25519"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"syscall"
	"testing"
	"time"

	"charm.land/ssh"
	gossh "golang.org/x/crypto/ssh"
)

// Use the same interpreter, PTY and control socket as the archive, with
// deterministic output and no dependency on a packaged zipapp.
const probe = `
import json, os, signal, sys, time, tty
assert sys.flags.isolated and sys.flags.no_user_site and sys.flags.ignore_environment
assert os.isatty(0) and os.isatty(1) and os.isatty(2)
assert os.environ['TERM'] == 'xterm-256color' and os.environ['SSH_CONNECTION']
assert os.getcwd() == os.environ['HOME'] == os.environ['XDG_CONFIG_HOME']
assert os.environ['LC_ALL'] == 'C.UTF-8'
assert 'DISPLAY' not in os.environ and {k for k in os.environ if k.startswith('BOREDOM_')} == {'BOREDOM_HISTORY'}
assert os.path.isabs(os.environ['BOREDOM_HISTORY'])
tty.setraw(0)
if sys.argv[1:]:
    assert sys.argv[1:] == ['--hosted']
    control = os.fdopen(3, 'rb', buffering=0)
    msg = json.loads(control.readline())
    assert msg['type'] == 'init' and msg['seed'] and msg['snapshot'] is None
    for part in (b'{"type":"ready",', b'"game":"five"}\n'):
        os.write(3, part)
    assert json.loads(control.readline())['mode'] == 'practice'
def size(*args):
    print(*os.get_terminal_size(), flush=True)
signal.signal(signal.SIGWINCH, size)
print(os.getpid(), os.getcwd(), flush=True)
size()
while True:
    key = os.read(0, 1)
    if key == b'q':
        print("bye", flush=True)
        break
    if key == b't':
        while True:
            print("tick", flush=True)
            time.sleep(.03)
    print(key.hex(), flush=True)
`

type arcadeTest struct {
	game     *gameServer
	listener *limitedListener
	addr     string
	cfg      gossh.ClientConfig
	key      gossh.PublicKey
}

func startArcade(t *testing.T, rank *ranking, idle time.Duration) *arcadeTest {
	t.Helper()
	return startArcadeWithLimits(t, rank, idle, defaultLimits.conns, defaultLimits.connsPerIP)
}

func startArcadeWithLimits(t *testing.T, rank *ranking, idle time.Duration, conns, perIP int) *arcadeTest {
	t.Helper()
	dir := t.TempDir()
	t.Setenv("BOREDOM_HISTORY", filepath.Join(dir, "history.db"))
	path := filepath.Join(dir, "probe.py")
	mustSSH(t, os.WriteFile(path, []byte(probe), 0600))
	return startArchive(t, rank, idle, conns, perIP, path)
}

func startArchive(t *testing.T, rank *ranking, idle time.Duration, conns, perIP int, path string) *arcadeTest {
	t.Helper()
	dir := t.TempDir()
	g, err := newGame("python3", path, rank)
	mustSSH(t, err)
	if cap(g.slots) != 12 || g.inputTimeout != 15*time.Minute {
		t.Fatal("wrong session limits")
	}
	if idle > 0 {
		g.inputTimeout = idle
	}
	host := filepath.Join(dir, "host")
	srv, err := g.server("127.0.0.1:0", host)
	mustSSH(t, err)
	if srv.MaxTimeout != time.Hour || srv.IdleTimeout != 15*time.Minute {
		t.Fatal("wrong SSH deadlines")
	}
	info, err := os.Stat(host)
	mustSSH(t, err)
	second, err := g.server(srv.Addr, host)
	mustSSH(t, err)
	hostKey := srv.HostSigners[0].PublicKey()
	if info.Mode().Perm() != 0600 || !ssh.KeysEqual(hostKey, second.HostSigners[0].PublicKey()) {
		t.Fatal("host key must be private and persistent")
	}
	tcp, err := net.Listen("tcp", srv.Addr)
	mustSSH(t, err)
	listener := limitListener(tcp, limits{conns: conns, connsPerIP: perIP})
	ended := make(chan error, 1)
	go func() { ended <- srv.Serve(listener) }()
	t.Cleanup(func() {
		_ = srv.Close()
		_ = listener.Close()
		g.shutdown()
		if err := <-ended; !errors.Is(err, ssh.ErrServerClosed) && !errors.Is(err, net.ErrClosed) {
			t.Error(err)
		}
	})
	_, private, err := ed25519.GenerateKey(nil)
	mustSSH(t, err)
	key, err := gossh.NewSignerFromKey(private)
	mustSSH(t, err)
	return &arcadeTest{g, listener, listener.Addr().String(), gossh.ClientConfig{
		User: "player", HostKeyCallback: gossh.FixedHostKey(hostKey),
		Auth: []gossh.AuthMethod{gossh.PublicKeys(key)},
	}, key.PublicKey()}
}

func mustSSH(t *testing.T, err error) {
	t.Helper()
	if err != nil {
		t.Fatal(err)
	}
}

func (a *arcadeTest) connect(t *testing.T) *gossh.Client {
	t.Helper()
	raw, err := net.DialTimeout("tcp", a.addr, 3*time.Second)
	mustSSH(t, err)
	mustSSH(t, raw.SetDeadline(time.Now().Add(10*time.Second)))
	conn, chans, reqs, err := gossh.NewClientConn(raw, a.addr, &a.cfg)
	mustSSH(t, err)
	client := gossh.NewClient(conn, chans, reqs)
	t.Cleanup(func() { _ = client.Close() })
	return client
}

type terminalProbe struct {
	*gossh.Session
	in   io.WriteCloser
	out  *bufio.Reader
	home string
	pid  int
}

func openProbe(t *testing.T, c *gossh.Client) *terminalProbe {
	t.Helper()
	s, err := c.NewSession()
	mustSSH(t, err)
	in, err := s.StdinPipe()
	mustSSH(t, err)
	out, err := s.StdoutPipe()
	mustSSH(t, err)
	mustSSH(t, s.RequestPty("untrusted", 30, 92, nil))
	mustSSH(t, s.Shell())
	return &terminalProbe{Session: s, in: in, out: bufio.NewReader(out)}
}

func (p *terminalProbe) line(t *testing.T) string {
	t.Helper()
	v, err := p.out.ReadString('\n')
	mustSSH(t, err)
	return strings.TrimSpace(v)
}

func (p *terminalProbe) ready(t *testing.T) {
	t.Helper()
	line := p.line(t)
	if _, err := fmt.Sscan(line, &p.pid, &p.home); err != nil || p.pid <= 0 {
		t.Fatalf("probe startup failed: %q", line)
	}
	if got := p.line(t); got != "92 30" {
		t.Fatalf("initial PTY size %q", got)
	}
}

func (p *terminalProbe) cleaned(t *testing.T) {
	t.Helper()
	for end := time.Now().Add(3 * time.Second); time.Now().Before(end); {
		if _, err := os.Stat(p.home); os.IsNotExist(err) && errors.Is(syscall.Kill(p.pid, 0), syscall.ESRCH) {
			return
		}
		time.Sleep(10 * time.Millisecond)
	}
	t.Fatalf("unreaped process %d or leftover home %s", p.pid, p.home)
}

func TestSSHRestrictions(t *testing.T) {
	a := startArcade(t, nil, 0)
	bad := a.cfg
	bad.Auth = []gossh.AuthMethod{gossh.Password("anything")}
	if c, err := gossh.Dial("tcp", a.addr, &bad); err == nil {
		c.Close()
		t.Fatal("connected without a key")
	}
	c := a.connect(t)
	if _, _, err := c.OpenChannel("direct-tcpip", nil); err == nil {
		t.Fatal("accepted forwarding")
	}
	ok, _, err := c.SendRequest("tcpip-forward", true, nil)
	mustSSH(t, err)
	if ok {
		t.Fatal("accepted reverse forwarding")
	}
	s, err := c.NewSession()
	mustSSH(t, err)
	if s.Setenv("PYTHONPATH", "bad") == nil || s.RequestSubsystem("sftp") == nil ||
		s.RequestPty("xterm", 65535, 65535, nil) == nil || s.Start("scp -t file") == nil {
		t.Fatal("accepted prohibited SSH request")
	}
	mustSSH(t, s.Shell())
	if s.Wait() == nil {
		t.Fatal("launched without a PTY")
	}
}

func TestSSHPlay(t *testing.T) {
	t.Setenv("DISPLAY", "local")
	t.Setenv("BOREDOM_API_SECRET", "private")
	a := startArcade(t, nil, 0)
	c := a.connect(t)
	first := openProbe(t, c)
	first.ready(t)
	second := openProbe(t, c)
	second.ready(t)
	if first.pid == second.pid || first.home == second.home {
		t.Fatal("shared game state")
	}
	mustSSH(t, first.WindowChange(300, 600))
	if got := first.line(t); got != "600 300" {
		t.Fatalf("resize %q", got)
	}
	_, err := io.WriteString(first.in, "\x1b[A")
	mustSSH(t, err)
	if first.line(t) != "1b" || first.line(t) != "5b" || first.line(t) != "41" {
		t.Fatal("raw input corrupted")
	}
	mustSSH(t, first.Close())
	first.cleaned(t)
	_, err = io.WriteString(second.in, "q")
	mustSSH(t, err)
	if got := second.line(t); got != "bye" {
		t.Fatalf("lost final output %q", got)
	}
	mustSSH(t, second.Wait())
	second.cleaned(t)
	third := openProbe(t, c)
	third.ready(t)
	mustSSH(t, c.Close())
	third.cleaned(t)
}

func TestSSHCapacity(t *testing.T) {
	a := startArcade(t, nil, 0)
	c := a.connect(t)
	for i := 0; i < cap(a.game.slots); i++ {
		if reason := a.game.acquire(""); reason != "" {
			t.Fatal(reason)
		}
		t.Cleanup(func() { a.game.release("") })
	}
	if openProbe(t, c).Wait() == nil {
		t.Fatal("accepted thirteenth session")
	}
}

func TestSSHHosted(t *testing.T) {
	ids := make(chan string, 2)
	api := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var body struct {
			ID string `json:"player_id"`
		}
		if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
			t.Error(err)
		}
		ids <- body.ID
		w.WriteHeader(http.StatusServiceUnavailable)
	}))
	defer api.Close()
	t.Setenv("BOREDOM_API_URL", api.URL)
	t.Setenv("BOREDOM_API_SECRET", "private")
	t.Setenv("BOREDOM_IDENTITY_SECRET", "identity")
	t.Setenv("BOREDOM_SEED_SECRET", "seed")
	rank, err := newRanking()
	mustSSH(t, err)
	a := startArcade(t, rank, 0)
	first := openProbe(t, a.connect(t))
	first.ready(t)
	if <-ids != rank.playerID(a.key.Marshal()) {
		t.Fatal("wrong authenticated identity")
	}
	a.cfg.User = "different-name"
	c := a.connect(t)
	if openProbe(t, c).Wait() == nil {
		t.Fatal("duplicate ranked key")
	}
	_, err = io.WriteString(first.in, "q")
	mustSSH(t, err)
	mustSSH(t, first.Wait())
	reconnected := openProbe(t, c)
	reconnected.ready(t)
}

func TestSSHInputOnlyTimeout(t *testing.T) {
	const idle = 700 * time.Millisecond
	a := startArcade(t, nil, idle)
	c := a.connect(t)
	p := openProbe(t, c)
	p.ready(t)
	time.Sleep(idle / 2)
	_, err := io.WriteString(p.in, "t")
	mustSSH(t, err)
	start := time.Now()
	for i := 0; i < 5; i++ {
		_, _, err := c.SendRequest("keepalive@openssh.com", true, nil)
		mustSSH(t, err)
		time.Sleep(idle / 8)
	}
	if n, err := io.Copy(io.Discard, p.out); err != nil || n < 10 {
		t.Fatalf("expected continuous output, got %d bytes, %v", n, err)
	}
	mustSSH(t, p.Wait())
	if elapsed := time.Since(start); elapsed < idle*9/10 || elapsed > 3*idle {
		t.Fatalf("input-only timer elapsed %v after last input", elapsed)
	}
	p.cleaned(t)
}

func TestSSHSlotDuringScoreCleanup(t *testing.T) {
	saving := make(chan struct{}, 1)
	unblock := make(chan struct{})
	rank := fakeRanking(t, func(w http.ResponseWriter, path string, req finishRequest) {
		switch path {
		case "/v1/attempts/start":
			fmt.Fprintf(w, `{"attempt_id":%q}`, req.AttemptID)
			return
		case "/v1/attempts/finish":
			saving <- struct{}{}
			<-unblock
		}
		writeSnapshot(w, req.Day)
	})
	a := startArcade(t, rank, 0)
	defer close(unblock)
	rankedProbe := strings.Replace(probe, "msg['snapshot'] is None", "msg['snapshot']", 1)
	rankedProbe = strings.Replace(rankedProbe, "== 'practice'", "== 'ranked'", 1)
	mustSSH(t, os.WriteFile(a.game.archive, []byte(rankedProbe), 0600))
	c := a.connect(t)
	p := openProbe(t, c)
	p.ready(t)
	mustSSH(t, c.Close())
	select {
	case <-saving:
	case <-time.After(3 * time.Second):
		t.Fatal("attempt was not closed")
	}
	for end := time.Now().Add(time.Second); len(a.game.slots) > 0; time.Sleep(5 * time.Millisecond) {
		if time.Now().After(end) {
			t.Fatal("exited game still holds a slot during HTTP cleanup")
		}
	}
	id := rank.playerID(a.key.Marshal())
	if reason := a.game.acquire(id); !strings.Contains(reason, "already") {
		if reason == "" {
			a.game.release(id)
		}
		t.Fatalf("ranked key was not reserved during cleanup: %q", reason)
	}
}

func TestBoundedScoreCleanup(t *testing.T) {
	g := &gameServer{slots: make(chan struct{}, 1), players: make(map[string]bool)}
	for _, id := range []string{"first", "second"} {
		if reason := g.acquire(id); reason != "" {
			t.Fatal(reason)
		}
		g.gameExited(id)
	}
	if g.draining != 1 || g.acquire("third") == "" {
		t.Fatal("unbounded cleanup")
	}
	g.release("second")
	g.release("first")
	if len(g.slots) != 0 || g.draining != 0 || len(g.players) != 0 {
		t.Fatal("cleanup left a reservation")
	}
	g.shutdown()
}
