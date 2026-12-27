package main

import (
	"context"
	"crypto/ed25519"
	"encoding/pem"
	"errors"
	"flag"
	"fmt"
	"log"
	"net"
	"os"
	"os/exec"
	"os/signal"
	"path/filepath"
	"syscall"
	"time"

	"charm.land/ssh"
	"charm.land/wish/v2"
	"charm.land/wish/v2/activeterm"
	gossh "golang.org/x/crypto/ssh"
)

func main() {
	listen := flag.String("listen", "127.0.0.1:2222", "SSH listen address")
	archive := flag.String("archive", "../boredom.pyz", "path to the game archive")
	hostKey := flag.String("host-key", "./host_ed25519", "persistent SSH private host key")
	python := flag.String("python", "/usr/bin/python3", "Python interpreter")
	debuggable := flag.Bool("debuggable", false, "let processes of the same user inspect this one, for profiling and load tests")
	var limit limits
	limit.register(flag.CommandLine)
	flag.Parse()

	if !*debuggable {
		if err := protectSecrets(); err != nil {
			log.Fatalf("protecting secrets: %v", err)
		}
	}
	rank, err := newRanking()
	if err != nil {
		log.Fatal(err)
	}
	game, err := newGame(*python, *archive, rank)
	if err != nil {
		log.Fatal(err)
	}
	if err := game.configure(limit); err != nil {
		log.Fatal(err)
	}
	srv, err := game.server(*listen, *hostKey)
	if err != nil {
		log.Fatal(err)
	}
	listener, err := net.Listen("tcp", srv.Addr)
	if err != nil {
		log.Fatal(err)
	}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	listener = limitListener(listener, limit)
	log.Printf("boredom SSH listening on %s, host key %s", listener.Addr(),
		gossh.FingerprintSHA256(srv.HostSigners[0].PublicKey()))
	go func() {
		<-ctx.Done()
		_ = listener.Close()
	}()
	err = srv.Serve(listener)
	_ = srv.Close()
	game.shutdown()
	if ctx.Err() == nil && !errors.Is(err, ssh.ErrServerClosed) {
		log.Fatal(err)
	}
}

func newGame(python, archive string, rank *ranking) (*gameServer, error) {
	python, err := exec.LookPath(python)
	if err != nil {
		return nil, err
	}
	python, err = filepath.Abs(python)
	if err != nil {
		return nil, err
	}
	archive, err = filepath.Abs(archive)
	if err != nil {
		return nil, err
	}
	if info, err := os.Stat(archive); err != nil {
		return nil, err
	} else if !info.Mode().IsRegular() {
		return nil, fmt.Errorf("%s is not a regular archive", archive)
	}
	g := &gameServer{python: python, archive: archive, rank: rank, players: make(map[string]bool)}
	if filepath.Ext(archive) == ".pyz" {
		if g.compiled, err = compileArchive(python, archive); err != nil {
			return nil, err
		}
	}
	return g, g.configure(defaultLimits)
}

// configure must be called before the server starts.
func (g *gameServer) configure(l limits) error {
	if err := l.validate(); err != nil {
		return err
	}
	g.slots = make(chan struct{}, l.sessions)
	g.inputTimeout, g.idleTimeout, g.maxTimeout = l.idle, l.idle, l.max
	return nil
}

func (g *gameServer) server(addr, path string) (*ssh.Server, error) {
	if err := ensureHostKey(path); err != nil {
		return nil, fmt.Errorf("SSH host key: %w", err)
	}
	srv, err := wish.NewServer(
		wish.WithAddress(addr),
		ssh.HostKeyFile(path),
		wish.WithPublicKeyAuth(func(_ ssh.Context, key ssh.PublicKey) bool { return key != nil }),
		wish.WithIdleTimeout(g.idleTimeout),
		wish.WithMaxTimeout(g.maxTimeout),
		wish.WithMiddleware(g.sessions, activeterm.Middleware()),
	)
	if err != nil {
		return nil, err
	}
	srv.HandshakeTimeout = 30 * time.Second
	srv.PtyCallback = func(_ ssh.Context, p ssh.Pty) bool { return windowSize(p.Window) != nil }
	srv.ChannelHandlers = map[string]ssh.ChannelHandler{"session": shellOnly}
	return srv, nil
}

// Wish's automatic generator also chmods the parent directory. Only create
// our private key, and never replace an existing or unreadable key.
func ensureHostKey(path string) error {
	info, err := os.Stat(path)
	if err == nil {
		if !info.Mode().IsRegular() || info.Mode().Perm()&0077 != 0 {
			return fmt.Errorf("%s must be a private file (mode 0600 or stricter)", path)
		}
		return nil
	}
	if !os.IsNotExist(err) {
		return err
	}
	_, key, err := ed25519.GenerateKey(nil)
	if err != nil {
		return err
	}
	block, err := gossh.MarshalPrivateKey(key, "boredom")
	if err != nil {
		return err
	}
	f, err := os.OpenFile(path, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
	if err != nil {
		return err
	}
	return errors.Join(pem.Encode(f, block), f.Close())
}
