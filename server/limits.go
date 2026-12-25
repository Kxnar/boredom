package main

import (
	"errors"
	"flag"
	"log"
	"net"
	"net/netip"
	"sync"
	"time"

	"golang.org/x/sys/unix"
)

type limits struct {
	sessions   int // games in progress
	conns      int // TCP connections, authenticated or not. 0 is unlimited
	connsPerIP int // of those, from one address. 0 is unlimited
	idle       time.Duration
	max        time.Duration
}

var defaultLimits = limits{
	sessions: 12, conns: 64, connsPerIP: 8, idle: 15 * time.Minute, max: time.Hour,
}

func (l *limits) register(f *flag.FlagSet) {
	*l = defaultLimits
	f.IntVar(&l.sessions, "max-sessions", l.sessions, "games in progress at once")
	f.IntVar(&l.conns, "max-conns", l.conns, "open connections, including unauthenticated ones (0 for no limit)")
	f.IntVar(&l.connsPerIP, "max-conns-per-ip", l.connsPerIP, "open connections from one IPv4 address or IPv6 /64 (0 for no limit)")
	f.DurationVar(&l.idle, "idle-timeout", l.idle, "end a game after this long without input")
	f.DurationVar(&l.max, "max-timeout", l.max, "end a connection after this long regardless of activity")
}

func (l limits) validate() error {
	switch {
	case l.sessions < 1:
		return errors.New("-max-sessions must be at least 1")
	case l.conns < 0 || l.connsPerIP < 0:
		return errors.New("connection limits cannot be negative")
	case l.conns > 0 && l.conns < l.sessions:
		return errors.New("-max-conns must be at least -max-sessions")
	case l.idle <= 0 || l.max <= 0:
		return errors.New("timeouts must be positive")
	}
	return nil
}

// limitedListener counts connections as soon as the kernel hands them over.
// The SSH library starts a goroutine and a 30 second handshake for every one
// it is given, long before a game slot or even a key is involved.
type limitedListener struct {
	net.Listener
	max, perIP int

	mu       sync.Mutex
	total    int
	byIP     map[netip.Prefix]int
	refused  int
	reported time.Time
}

func limitListener(l net.Listener, limit limits) *limitedListener {
	return &limitedListener{
		Listener: l, max: limit.conns, perIP: limit.connsPerIP, byIP: make(map[netip.Prefix]int),
	}
}

func (l *limitedListener) Accept() (net.Conn, error) {
	for {
		conn, err := l.Listener.Accept()
		if err != nil {
			return nil, err
		}
		source := sourceNetwork(conn.RemoteAddr())
		if l.admit(source) {
			return &limitedConn{Conn: conn, release: sync.OnceFunc(func() { l.release(source) })}, nil
		}
		_ = conn.Close()
	}
}

func (l *limitedListener) admit(source netip.Prefix) bool {
	l.mu.Lock()
	defer l.mu.Unlock()
	if (l.max > 0 && l.total >= l.max) || (l.perIP > 0 && l.byIP[source] >= l.perIP) {
		l.refused++
		// A flood must not become a flood of log lines, nor log addresses.
		if now := time.Now(); now.Sub(l.reported) >= time.Minute {
			log.Printf("connection limit: refused %d since the last report, %d open", l.refused, l.total)
			l.refused, l.reported = 0, now
		}
		return false
	}
	l.total++
	l.byIP[source]++
	return true
}

func (l *limitedListener) release(source netip.Prefix) {
	l.mu.Lock()
	defer l.mu.Unlock()
	l.total--
	if l.byIP[source]--; l.byIP[source] == 0 {
		delete(l.byIP, source)
	}
}

// One IPv6 customer usually controls at least a /64, so count it as one source.
func sourceNetwork(addr net.Addr) netip.Prefix {
	tcp, ok := addr.(*net.TCPAddr)
	if !ok {
		return netip.Prefix{}
	}
	ip := tcp.AddrPort().Addr().Unmap().WithZone("")
	bits := 32
	if ip.Is6() {
		bits = 64
	}
	p, _ := ip.Prefix(bits)
	return p
}

type limitedConn struct {
	net.Conn
	release func()
}

func (c *limitedConn) Close() error {
	err := c.Conn.Close()
	c.release()
	return err
}

// The games run as the same user as this process, which holds the API,
// identity and seed secrets in its environment. Marking it undumpable stops
// that user from reading its memory or /proc/<pid>/environ. The kernel clears
// the flag on exec, so child processes are unaffected.
func protectSecrets() error {
	return unix.Prctl(unix.PR_SET_DUMPABLE, 0, 0, 0, 0)
}
