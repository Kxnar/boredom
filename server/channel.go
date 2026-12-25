package main

import (
	"charm.land/ssh"
	gossh "golang.org/x/crypto/ssh"
)

// Charm's default session accepts env and agent forwarding requests before
// Wish middleware runs. Filter at the channel boundary instead. Keep resize
// events separate so the request loop never mutates the initial Pty while
// middleware reads it, or blocks on a burst of window changes.
type shellChannel struct {
	gossh.NewChannel
	windows chan ssh.Window
	done    chan struct{} // closed once nothing reads the session's requests
}

// Any key can authenticate, and a channel that never asks for a shell does
// not use a game slot. Bound them so one connection cannot pile them up.
const maxChannels = 8

type channelCountKey struct{}

func addChannels(ctx ssh.Context, n int) bool {
	ctx.Lock()
	defer ctx.Unlock()
	open, _ := ctx.Value(channelCountKey{}).(int)
	if open+n > maxChannels {
		return false
	}
	ctx.SetValue(channelCountKey{}, open+n)
	return true
}

type shellSession struct {
	ssh.Session
	windows <-chan ssh.Window
}

func (s shellSession) Pty() (ssh.Pty, <-chan ssh.Window, bool) {
	p, _, ok := s.Session.Pty()
	return p, s.windows, ok
}

func shellOnly(srv *ssh.Server, conn *gossh.ServerConn, ch gossh.NewChannel, ctx ssh.Context) {
	if !addChannels(ctx, 1) {
		_ = ch.Reject(gossh.ResourceShortage, "too many sessions on this connection")
		return
	}
	defer addChannels(ctx, -1)
	channel := shellChannel{ch, make(chan ssh.Window, 1), make(chan struct{})}
	defer close(channel.done)
	sessionServer := &ssh.Server{
		PtyHandler:  srv.PtyHandler,
		PtyCallback: srv.PtyCallback,
		Handler: func(s ssh.Session) {
			srv.Handler(shellSession{s, channel.windows})
		},
	}
	ssh.DefaultSessionHandler(sessionServer, conn, channel, ctx)
}

func (c shellChannel) Accept() (gossh.Channel, <-chan *gossh.Request, error) {
	ch, requests, err := c.NewChannel.Accept()
	if err != nil {
		return nil, nil, err
	}
	allowed := make(chan *gossh.Request)
	go func() {
		defer close(allowed)
		defer close(c.windows)
		for req := range requests {
			switch {
			case req.Type == "pty-req", req.Type == "shell" && len(req.Payload) == 0:
				select {
				case allowed <- req:
				case <-c.done:
					// The handler has gone, for example after a panic. Keep
					// draining, as unread requests stall the whole connection.
					_ = req.Reply(false, nil)
				}
			case req.Type == "window-change":
				var w struct{ Cols, Rows, X, Y uint32 }
				if gossh.Unmarshal(req.Payload, &w) != nil {
					_ = req.Reply(false, nil)
					continue
				}
				win := ssh.Window{Width: int(w.Cols), Height: int(w.Rows),
					WidthPixels: int(w.X), HeightPixels: int(w.Y)}
				if windowSize(win) == nil {
					_ = req.Reply(false, nil)
					continue
				}
				select {
				case <-c.windows:
				default:
				}
				c.windows <- win
				_ = req.Reply(true, nil)
			default:
				_ = req.Reply(false, nil)
			}
		}
	}()
	return ch, allowed, nil
}
