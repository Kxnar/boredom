package main

import (
	"bufio"
	"bytes"
	"fmt"
	"os"
	"path/filepath"
	"strconv"
	"strings"
)

// Linux reports process CPU time in USER_HZ ticks, which is 100 on every
// architecture Go supports.
const clockTicks = 100

type procStat struct {
	pid, ppid, threads int
	comm               string
	// Own time, and the time of children that have been reaped.
	cpu, childCPU int64
}

func readStat(pid int) (procStat, error) {
	data, err := os.ReadFile(fmt.Sprintf("/proc/%d/stat", pid))
	if err != nil {
		return procStat{}, err
	}
	// The command name is in parentheses and may itself contain spaces.
	open, end := bytes.IndexByte(data, '('), bytes.LastIndexByte(data, ')')
	if open < 0 || end < open {
		return procStat{}, fmt.Errorf("malformed stat for %d", pid)
	}
	f := strings.Fields(string(data[end+1:]))
	if len(f) < 18 {
		return procStat{}, fmt.Errorf("short stat for %d", pid)
	}
	n := func(i int) int64 { v, _ := strconv.ParseInt(f[i], 10, 64); return v }
	return procStat{
		pid: pid, ppid: int(n(1)), threads: int(n(17)), comm: string(data[open+1 : end]),
		cpu: n(11) + n(12), childCPU: n(13) + n(14),
	}, nil
}

// descendants lists every process below root, including unreaped zombies.
func descendants(root int) []procStat {
	entries, _ := os.ReadDir("/proc")
	children := map[int][]procStat{}
	for _, e := range entries {
		pid, err := strconv.Atoi(e.Name())
		if err != nil {
			continue
		}
		if st, err := readStat(pid); err == nil {
			children[st.ppid] = append(children[st.ppid], st)
		}
	}
	var out []procStat
	for queue := []int{root}; len(queue) > 0; queue = queue[1:] {
		for _, st := range children[queue[0]] {
			out = append(out, st)
			queue = append(queue, st.pid)
		}
	}
	return out
}

type memory struct {
	RSS     float64 `json:"rss_mib"`
	PSS     float64 `json:"pss_mib"`
	Private float64 `json:"private_mib"`
	Swap    float64 `json:"swap_pss_mib"`
}

func (m *memory) add(o memory) {
	m.RSS += o.RSS
	m.PSS += o.PSS
	m.Private += o.Private
	m.Swap += o.Swap
}

func readMemory(pid int) (memory, error) {
	f, err := os.Open(fmt.Sprintf("/proc/%d/smaps_rollup", pid))
	if err != nil {
		return memory{}, err
	}
	defer f.Close()
	var m memory
	s := bufio.NewScanner(f)
	for s.Scan() {
		name, rest, ok := strings.Cut(s.Text(), ":")
		fields := strings.Fields(rest)
		if !ok || len(fields) != 2 {
			continue
		}
		kib, _ := strconv.ParseFloat(fields[0], 64)
		switch name {
		case "Rss":
			m.RSS = kib / 1024
		case "Pss":
			m.PSS = kib / 1024
		case "Private_Clean", "Private_Dirty":
			m.Private += kib / 1024
		case "SwapPss":
			m.Swap = kib / 1024
		}
	}
	return m, s.Err()
}

// Idle keep-alive connections to the ranking API are intentional, so split
// the server's descriptors by what they hold before calling any a leak.
type descriptors struct {
	Total    int `json:"total"`
	Clients  int `json:"ssh_clients"`
	Outbound int `json:"api_connections"`
	PTYs     int `json:"ptys"`
	Other    int `json:"other"`
}

func readDescriptors(pid, listenPort int) (descriptors, error) {
	dir := fmt.Sprintf("/proc/%d/fd", pid)
	entries, err := os.ReadDir(dir)
	if err != nil {
		return descriptors{}, err
	}
	tcp := map[string]string{} // socket inode to client or outbound
	for _, name := range []string{"tcp", "tcp6"} {
		data, _ := os.ReadFile(fmt.Sprintf("/proc/%d/net/%s", pid, name))
		for _, line := range strings.Split(string(data), "\n") {
			f := strings.Fields(line)
			if len(f) < 10 || !strings.Contains(f[1], ":") {
				continue
			}
			const listening = "0A"
			_, hex, _ := strings.Cut(f[1], ":")
			port, _ := strconv.ParseInt(hex, 16, 32)
			switch {
			case f[3] == listening:
			case int(port) == listenPort:
				tcp[f[9]] = "client"
			default:
				tcp[f[9]] = "outbound"
			}
		}
	}
	var d descriptors
	for _, e := range entries {
		target, err := os.Readlink(filepath.Join(dir, e.Name()))
		if err != nil {
			continue // closed since the directory was listed
		}
		d.Total++
		inode := strings.TrimSuffix(strings.TrimPrefix(target, "socket:["), "]")
		switch {
		case tcp[inode] == "client":
			d.Clients++
		case tcp[inode] == "outbound":
			d.Outbound++
		case strings.HasSuffix(target, "/ptmx"):
			d.PTYs++
		default:
			d.Other++
		}
	}
	return d, nil
}

type resources struct {
	Processes int         `json:"python_processes"`
	Others    int         `json:"other_processes"`
	Tasks     int         `json:"tasks"` // threads of every process, as systemd's TasksMax counts them
	Server    memory      `json:"server"`
	Python    memory      `json:"python_total"`
	PerPython []float64   `json:"python_pss_mib_each,omitempty"`
	Total     memory      `json:"total"`
	FDs       descriptors `json:"server_fds"`
	cpu       int64
}

func sample(pid, port int) (resources, error) {
	var r resources
	server, err := readStat(pid)
	if err != nil {
		return r, fmt.Errorf("server process: %w", err)
	}
	r.cpu, r.Tasks = server.cpu+server.childCPU, server.threads
	if r.Server, err = readMemory(pid); err != nil {
		return r, err
	}
	r.Total = r.Server
	for _, st := range descendants(pid) {
		r.cpu += st.cpu + st.childCPU
		r.Tasks += st.threads
		m, err := readMemory(st.pid)
		if err != nil {
			m = memory{} // zombie, or exited while being read
		}
		if strings.HasPrefix(st.comm, "python") {
			r.Processes++
			r.PerPython = append(r.PerPython, m.PSS)
			r.Python.add(m)
		} else {
			r.Others++
		}
		r.Total.add(m)
	}
	r.FDs, err = readDescriptors(pid, port)
	return r, err
}
