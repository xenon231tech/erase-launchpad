package erase_launchpad_meta

import (
	"strings"
	"testing"

	"chain"

	"gno.land/p/nt/testutils/v0"
	"gno.land/p/nt/uassert/v0"
	launchpad "gno.land/r/g1wxpdsh7kt77eg4pm4wc2jx9lm5q5afnx6y053r/erase_launchpad"
)

func launchpadAddr() address {
	return chain.PackageAddress("gno.land/r/g1wxpdsh7kt77eg4pm4wc2jx9lm5q5afnx6y053r/erase_launchpad")
}

// resetMeta wipes all registry state (tests share one package
// instance). The launchpad's own state cannot be reset from here
// (unexported), so each test launches its own token with a unique
// symbol and captures the returned ID.
func resetMeta() {
	images = make(map[string]string)
	imageOrder = nil
}

// createTokenAs launches a token in the launchpad as user, mirroring
// the launchpad's own test helper (creation fee receipt on the realm).
func createTokenAs(cur realm, user address, name, symbol, desc string) string {
	testing.IssueCoins(launchpadAddr(), chain.Coins{{Denom: "ugnot", Amount: 10000}})
	testing.SetRealm(testing.NewUserRealm(user))
	testing.SetOriginSend(chain.Coins{{Denom: "ugnot", Amount: 10000}})
	return launchpad.CreateToken(cross(cur), name, symbol, desc)
}

// setImageAs calls SetImage as user.
func setImageAs(cur realm, user address, id, url string) {
	testing.SetRealm(testing.NewUserRealm(user))
	SetImage(cross(cur), id, url)
}

// clearImageAs calls ClearImage as user.
func clearImageAs(cur realm, user address, id string) {
	testing.SetRealm(testing.NewUserRealm(user))
	ClearImage(cross(cur), id)
}

func TestSetImageByCreator(cur realm, t *testing.T) {
	resetMeta()
	alice := testutils.TestAddress("meta-alice1")
	id := createTokenAs(cur, alice, "Meta Coin", "MTA", "first meta test token")

	setImageAs(cur, alice, id, "https://example.com/coin.png")
	uassert.Equal(t, "https://example.com/coin.png", GetImage(id))
	uassert.Equal(t, int64(1), ImageCount())

	// The creator can replace their own image.
	setImageAs(cur, alice, id, "https://example.com/coin-v2.webp")
	uassert.Equal(t, "https://example.com/coin-v2.webp", GetImage(id))
	uassert.Equal(t, int64(1), ImageCount())
}

func TestSetImageByNonCreator(cur realm, t *testing.T) {
	resetMeta()
	alice := testutils.TestAddress("meta-alice2")
	bob := testutils.TestAddress("meta-bob2")
	id := createTokenAs(cur, alice, "Meta Coin Two", "MTB", "second meta test token")

	uassert.AbortsWithMessage(t, cur, "only the token creator can set its image", func() {
		setImageAs(cur, bob, id, "https://example.com/evil.png")
	})
	// Nothing was stored for the token.
	uassert.Equal(t, "", GetImage(id))
	uassert.Equal(t, int64(0), ImageCount())

	// A non-creator cannot set an image even after the creator cleared it.
	setImageAs(cur, alice, id, "https://example.com/coin.png")
	clearImageAs(cur, alice, id)
	uassert.AbortsWithMessage(t, cur, "only the token creator can set its image", func() {
		setImageAs(cur, bob, id, "https://example.com/evil.png")
	})
	uassert.Equal(t, "", GetImage(id))
}

func TestClearImage(cur realm, t *testing.T) {
	resetMeta()
	alice := testutils.TestAddress("meta-alice3")
	bob := testutils.TestAddress("meta-bob3")
	id := createTokenAs(cur, alice, "Meta Coin Three", "MTC", "third meta test token")

	setImageAs(cur, alice, id, "https://example.com/coin.png")
	uassert.Equal(t, int64(1), ImageCount())

	uassert.AbortsWithMessage(t, cur, "only the token creator can clear its image", func() {
		clearImageAs(cur, bob, id)
	})
	uassert.Equal(t, "https://example.com/coin.png", GetImage(id))

	clearImageAs(cur, alice, id)
	uassert.Equal(t, "", GetImage(id))
	uassert.Equal(t, int64(0), ImageCount())

	// Clearing an already-unset image is a no-op, not an error.
	clearImageAs(cur, alice, id)
	uassert.Equal(t, "", GetImage(id))
}

func TestInvalidURLs(cur realm, t *testing.T) {
	resetMeta()
	alice := testutils.TestAddress("meta-alice4")
	id := createTokenAs(cur, alice, "Meta Coin Four", "MTD", "fourth meta test token")

	bad := []string{
		"",
		"http://example.com/coin.png",                  // not https
		"ftp://example.com/coin.png",                   // wrong scheme
		"https://example.com/coin.bmp",                 // unsupported extension
		"https://example.com/coin.svg",                 // svg rejected (can carry scripts)
		"https://example.com/",                         // no extension, not a Blob host
		"https://example.com/coin.png ",                // trailing whitespace
		"https://exa mple.com/coin.png",                // whitespace inside
		"https://" + strings.Repeat("a", 500) + ".png", // over 500 characters
	}
	for _, u := range bad {
		u := u
		uassert.AbortsWithMessage(t, cur, "image URL must be an https URL up to 500 characters ending in .png, .jpg, .jpeg, .webp or .gif, or a Vercel Blob URL", func() {
			setImageAs(cur, alice, id, u)
		})
	}
	uassert.Equal(t, "", GetImage(id))
	uassert.Equal(t, int64(0), ImageCount())

	good := []string{
		"https://example.com/coin.png",
		"https://example.com/coin.JPG", // extension check is case-insensitive
		"https://example.com/coin.jpeg",
		"https://example.com/coin.webp",
		"https://example.com/coin.gif",
		"https://example.com/coin.png?v=2",                           // query string allowed
		"https://abc123.public.blob.vercel-storage.com/token-xyz",    // Blob host, no extension
		"https://abc123.public.blob.vercel-storage.com/a/b/coin.png", // Blob host with path
	}
	for _, u := range good {
		u := u
		setImageAs(cur, alice, id, u)
		uassert.Equal(t, u, GetImage(id))
	}
	uassert.Equal(t, int64(1), ImageCount())
}

func TestGetImageUnset(cur realm, t *testing.T) {
	resetMeta()
	alice := testutils.TestAddress("meta-alice5")
	id := createTokenAs(cur, alice, "Meta Coin Five", "MTE", "fifth meta test token")

	uassert.Equal(t, "", GetImage(id))
	uassert.Equal(t, int64(0), ImageCount())
}

func TestUnknownToken(cur realm, t *testing.T) {
	resetMeta()
	alice := testutils.TestAddress("meta-alice6")

	uassert.AbortsWithMessage(t, cur, "token not found", func() {
		setImageAs(cur, alice, "999999", "https://example.com/coin.png")
	})
	uassert.AbortsWithMessage(t, cur, "token not found", func() {
		GetImage("999999")
	})
	uassert.AbortsWithMessage(t, cur, "token not found", func() {
		clearImageAs(cur, alice, "999999")
	})
}

func TestRender(cur realm, t *testing.T) {
	resetMeta()
	alice := testutils.TestAddress("meta-alice7")
	id := createTokenAs(cur, alice, "Meta Coin Seven", "MTG", "seventh meta test token")

	setImageAs(cur, alice, id, "https://example.com/secret.png")
	out := Render("")
	uassert.True(t, strings.Contains(out, "Tokens with images: 1"))
	uassert.True(t, strings.Contains(out, "Token #"+id))
	// Render must never show user-supplied text (the URL).
	uassert.False(t, strings.Contains(out, "secret.png"))
	uassert.False(t, strings.Contains(out, "example.com"))

	clearImageAs(cur, alice, id)
	out = Render("")
	uassert.True(t, strings.Contains(out, "Tokens with images: 0"))
	uassert.False(t, strings.Contains(out, "Token #"+id))
}
