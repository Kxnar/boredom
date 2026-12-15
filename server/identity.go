package main

import (
	"crypto/hmac"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"fmt"
)

func keyedDigest(secret string, data []byte) string {
	h := hmac.New(sha256.New, []byte(secret))
	h.Write(data)
	return hex.EncodeToString(h.Sum(nil))
}

// key is the authenticated SSH public key's wire encoding, never the username.
func (r *ranking) playerID(key []byte) string {
	return keyedDigest(r.identitySecret, key)
}

func (r *ranking) dailySeed(day string) string {
	return keyedDigest(r.seedSecret, []byte("v1/"+day))[:24]
}

func practiceSeed() string {
	var b [12]byte
	rand.Read(b[:])
	return hex.EncodeToString(b[:])
}

func attemptUUID() string {
	var b [16]byte
	rand.Read(b[:])
	b[6] = b[6]&0x0f | 0x40
	b[8] = b[8]&0x3f | 0x80
	return fmt.Sprintf("%x-%x-%x-%x-%x", b[:4], b[4:6], b[6:8], b[8:10], b[10:])
}
