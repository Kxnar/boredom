package main

import (
	"context"
	"errors"
	"fmt"
	"io"
	"log"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"sync"
	"syscall"
	"time"

	"charm.land/ssh"
	"charm.land/wish/v2"
	"github.com/creack/pty"
	"golang.org/x/sys/unix"
)

type gameServer struct {
	python, archive string
	compiled        *os.File
	rank            *ranking
	slots           chan struct{}
	inputTimeout    time.Duration // without a keystroke
	idleTimeout     time.Duration // without any SSH traffic
	maxTimeout      time.Duration

	mu       sync.Mutex
	players  map[string]bool // ranked key -> still occupies a game slot
	draining int
	stopping bool
	active   sync.WaitGroup
}

func (g *gameServer) acquire(id string) string {
	g.mu.Lock()
	defer g.mu.Unlock()
	if g.stopping {
		return "The arcade is shutting down."
	}
	if _, reserved := g.players[id]; id != "" && reserved {
		return "This key already has an active ranked session."
	}
	select {
	case g.slots <- struct{}{}:
		if id != "" {
			g.players[id] = true
		}
		g.active.Add(1)
		return ""
	default:
		return "The arcade is full. Please try again later."
	}
}

// A reaped game no longer needs a PTY slot. Keep its ranked key reserved
// until the Worker finishes, and bound outstanding cleanup to one extra wave.
// If cleanup is already full, retain the original slot for backpressure.
func (g *gameServer) gameExited(id string) {
	g.mu.Lock()
	defer g.mu.Unlock()
	if g.players[id] && g.draining < cap(g.slots) {
		g.players[id] = false
		g.draining++
		<-g.slots
	}
}

func (g *gameServer) release(id string) {
	g.mu.Lock()
	if id == "" || g.players[id] {
		<-g.slots
	} else {
		g.draining--
	}
	delete(g.players, id)
	g.mu.Unlock()
	g.active.Done()
}

// Closing Wish disconnects clients but does not join their session handlers.
func (g *gameServer) shutdown() {
	g.mu.Lock()
	g.stopping = true
	g.mu.Unlock()
	g.active.Wait()
	if g.compiled != nil {
		g.compiled.Close()
	}
}

func (g *gameServer) sessions(next ssh.Handler) ssh.Handler {
	return func(s ssh.Session) {
		var id string
		if g.rank != nil {
			key := s.PublicKey()
			if key == nil {
				wish.Fatalln(s, "A public key is required.")
				return
			}
			id = g.rank.playerID(key.Marshal())
		}
		if reason := g.acquire(id); reason != "" {
			wish.Fatalln(s, reason)
			return
		}
		defer g.release(id)
		if err := g.play(s, id); err != nil {
			log.Printf("game session: %v", err)
			wish.Fatalln(s, "The game could not continue.")
			return
		}
		next(s)
	}
}

// Wish counts SSH keepalives and outgoing frames as activity. Only the
// player's input should keep the game alive.
type playerInput struct {
	io.Reader
	idle    *time.Timer
	timeout time.Duration
}

func (in playerInput) Read(data []byte) (int, error) {
	n, err := in.Reader.Read(data)
	if n > 0 {
		in.idle.Reset(in.timeout)
	}
	return n, err
}

// Reject dimensions that overflow the PTY or would allocate more than
// a million cells per Python frame. Preserve accepted sizes exactly.
func windowSize(w ssh.Window) *pty.Winsize {
	if w.Width <= 0 {
		w.Width = 80
	}
	if w.Height <= 0 {
		w.Height = 24
	}
	if w.Width > 65535 || w.Height > 65535 || w.WidthPixels > 65535 || w.HeightPixels > 65535 ||
		w.Width*w.Height > 1<<20 {
		return nil
	}
	return &pty.Winsize{
		Cols: uint16(w.Width), Rows: uint16(w.Height),
		X: uint16(w.WidthPixels), Y: uint16(w.HeightPixels),
	}
}

func controlPair() (net.Conn, *os.File, error) {
	fds, err := unix.Socketpair(unix.AF_UNIX, unix.SOCK_STREAM|unix.SOCK_CLOEXEC, 0)
	if err != nil {
		return nil, nil, err
	}
	parent := os.NewFile(uintptr(fds[0]), "ranking")
	child := os.NewFile(uintptr(fds[1]), "game")
	conn, err := net.FileConn(parent)
	_ = parent.Close() // FileConn owns a duplicate.
	if err != nil {
		_ = child.Close()
		return nil, nil, err
	}
	return conn, child, nil
}

// Set hard limits in the child before loading game code. Keep any stricter
// inherited limits. CPU seconds exclude time waiting for the player's input.
const launchGame = `
import resource, runpy, sys
for kind, cap in ((resource.RLIMIT_AS, 256 << 20), (resource.RLIMIT_CPU, 300),
                  (resource.RLIMIT_CORE, 0), (resource.RLIMIT_NOFILE, 128)):
    resource.setrlimit(kind, tuple(cap if n == resource.RLIM_INFINITY else min(cap, n)
                                  for n in resource.getrlimit(kind)))
del sys.argv[0]
runpy.run_path(sys.argv[0], run_name="__main__")
`

func (g *gameServer) play(s ssh.Session, id string) error {
	home, err := os.MkdirTemp("", "boredom-")
	if err != nil {
		return err
	}
	defer os.RemoveAll(home)

	ctx, cancel := context.WithCancel(s.Context())
	defer cancel()
	// Isolated mode ignores PYTHON* variables, the user's site-packages and
	// the working directory, so only the archive and system Python are loaded.
	cmd := exec.CommandContext(ctx, g.python, "-I", "-S", "-c", launchGame)
	// Let Python restore terminal modes on idle expiry, then force a stuck
	// process to exit. Wait always reaps it.
	cmd.Cancel = func() error { return cmd.Process.Signal(syscall.SIGTERM) }
	cmd.WaitDelay = time.Second
	cmd.Dir = home
	cmd.Env = []string{
		"LANG=C.UTF-8", "LC_ALL=C.UTF-8", "TERM=xterm-256color",
		"HOME=" + home, "XDG_CONFIG_HOME=" + home, "SSH_CONNECTION=1",
		"BOREDOM_HISTORY=" + g.historyPath(),
	}
	var control net.Conn
	if g.rank != nil {
		conn, child, err := controlPair()
		if err != nil {
			return err
		}
		control = conn
		cmd.ExtraFiles = []*os.File{child} // fd 3
	}
	archive := g.archive
	if g.compiled != nil {
		archive = fmt.Sprintf("/proc/self/fd/%d", 3+len(cmd.ExtraFiles))
		cmd.ExtraFiles = append(cmd.ExtraFiles, g.compiled)
	}
	cmd.Args = append(cmd.Args, archive)
	if control != nil {
		cmd.Args = append(cmd.Args, "--hosted")
	}
	p, windows, _ := s.Pty()
	master, err := g.startGame(cmd, windowSize(p.Window))
	if control != nil {
		_ = cmd.ExtraFiles[0].Close()
	}
	if err != nil {
		if control != nil {
			_ = control.Close()
		}
		return err
	}
	defer master.Close()
	if control != nil {
		finished := make(chan struct{})
		go func() {
			defer close(finished)
			defer control.Close()
			if err := g.rank.serve(ctx, id, control); err != nil && ctx.Err() == nil {
				log.Print("ranking control stream ended unexpectedly")
				cancel()
			}
		}()
		defer func() {
			cancel()
			_ = control.Close()
			g.gameExited(id)
			<-finished
		}()
	}

	idle := time.NewTimer(g.inputTimeout)
	defer idle.Stop()
	go func() {
		_, _ = io.Copy(master, playerInput{s, idle, g.inputTimeout})
		cancel() // EOF also closes one channel on a multiplexed connection.
	}()
	drained := make(chan struct{})
	go func() {
		defer close(drained)
		_, err := io.Copy(s, master)
		// Linux PTY masters return EIO when the slave closes normally.
		if err != nil && !errors.Is(err, unix.EIO) {
			cancel()
		}
	}()
	wait := make(chan error, 1)
	go func() { wait <- cmd.Wait() }()
	for {
		select {
		case <-idle.C:
			cancel()
		case w, ok := <-windows:
			if !ok {
				windows = nil
				cancel()
			} else if err := pty.Setsize(master, windowSize(w)); err != nil {
				cancel()
			}
		case err := <-wait:
			// Send the final terminal restoration sequences before Wish exits.
			select {
			case <-drained:
			case <-time.After(time.Second):
			}
			if ctx.Err() != nil {
				return nil
			}
			return err
		}
	}
}

// Keep the game's default history location relative to the original archive.
func (g *gameServer) historyPath() string {
	if path := os.Getenv("BOREDOM_HISTORY"); path != "" {
		return path
	}
	return filepath.Join(filepath.Dir(g.archive), ".archive", "answers.db")
}
