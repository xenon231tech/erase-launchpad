// Package erase_launchpad_meta is the token-image registry for Erase
// Launchpad (Gnome Tavern Hackathon, Onyx testnet only — play money,
// no value).
//
// The live launchpad realm (gno.land/r/g1wxpdsh7kt77eg4pm4wc2jx9lm5q5afnx6y053r/erase_launchpad)
// is immutable and its CreateToken has no image field, so token
// images live here instead, in a separate realm that maps a launchpad
// token ID to an image URL. The website reads GetImage per token and
// falls back to a generated gradient tile while this realm is not yet
// enabled or a token has no image.
//
// Creator enforcement is done ON-CHAIN, not in the frontend: SetImage
// and ClearImage call the launchpad's GetToken and compare the caller
// against the token's recorded creator (field 4 of the pipe-delimited
// GetToken line). Only the creator can set or clear their token's
// image; anyone can read any image.
//
// The cross-realm import is what makes that possible. It resolves
// on-chain against the deployed launchpad realm. Locally, `gno test`
// resolves it from the module cache — see README.md for the one-time
// cache-seed step (the cache + marker), needed because the test runner
// cannot reach the testnet RPC from this machine.
//
// Security notes (same rules as the launchpad realm):
//   - Every state-changing entry requires cur.Previous().IsUserCall().
//   - Image URLs are validated: https only, at most 500 characters,
//     no whitespace, and either a Vercel Blob host or an image
//     extension (.png/.jpg/.jpeg/.webp/.gif, query strings allowed).
//     SVG is deliberately rejected (it can carry scripts).
//   - Getters return values, never pointers to internal state.
//   - Render shows only numbers and token IDs — never user-supplied
//     text (no URLs in Render).
package erase_launchpad_meta

import (
	"strconv"
	"strings"

	launchpad "gno.land/r/g1wxpdsh7kt77eg4pm4wc2jx9lm5q5afnx6y053r/erase_launchpad"
)

// Image URL rules.
const (
	maxImageURLLen = 500
)

var (
	images     map[string]string // tokenID -> image URL
	imageOrder []string          // token IDs with images, in set order
)

func init(cur realm) {
	images = make(map[string]string)
}

// mustCreator returns the creator address (bech32 string) of a token,
// parsed from the launchpad's GetToken line (field 4). It panics
// "token not found" for unknown token IDs (via GetToken) and on an
// unexpected GetToken format.
func mustCreator(tokenID string) string {
	line := launchpad.GetToken(tokenID)
	parts := strings.Split(line, "|")
	if len(parts) < 5 {
		panic("unexpected launchpad GetToken format")
	}
	return parts[4]
}

// validImageURL checks an image URL: https only, at most 500
// characters, no whitespace, and either a Vercel Blob host
// (*.blob.vercel-storage.com) or an image extension (.png/.jpg/
// .jpeg/.webp/.gif, case-insensitive, query strings and fragments
// allowed).
func validImageURL(u string) bool {
	if len(u) == 0 || len(u) > maxImageURLLen {
		return false
	}
	if strings.ContainsAny(u, " \t\n\r") {
		return false
	}
	if !strings.HasPrefix(u, "https://") {
		return false
	}
	rest := u[len("https://"):]
	if len(rest) == 0 {
		return false
	}
	// Host check for Vercel Blob URLs (allowed regardless of extension).
	host := rest
	if i := strings.Index(rest, "/"); i >= 0 {
		host = rest[:i]
	}
	if strings.HasSuffix(host, ".blob.vercel-storage.com") || host == "blob.vercel-storage.com" {
		return true
	}
	// Extension check on the path, ignoring any query/fragment.
	base := strings.ToLower(u)
	if i := strings.Index(base, "?"); i >= 0 {
		base = base[:i]
	}
	if i := strings.Index(base, "#"); i >= 0 {
		base = base[:i]
	}
	for _, ext := range []string{".png", ".jpg", ".jpeg", ".webp", ".gif"} {
		if strings.HasSuffix(base, ext) {
			return true
		}
	}
	return false
}

// removeFromOrder drops a token ID from imageOrder, if present.
func removeFromOrder(tokenID string) {
	for i, id := range imageOrder {
		if id == tokenID {
			imageOrder = append(imageOrder[:i], imageOrder[i+1:]...)
			return
		}
	}
}

// SetImage sets the image URL for a token. Only the token's creator
// (as recorded by the launchpad) can call it.
func SetImage(cur realm, tokenID, imageURL string) {
	if !cur.Previous().IsUserCall() {
		panic("SetImage must be called directly by a user")
	}
	if !validImageURL(imageURL) {
		panic("image URL must be an https URL up to 500 characters ending in .png, .jpg, .jpeg, .webp or .gif, or a Vercel Blob URL")
	}
	caller := cur.Previous().Address().String()
	if caller != mustCreator(tokenID) {
		panic("only the token creator can set its image")
	}
	if _, ok := images[tokenID]; !ok {
		imageOrder = append(imageOrder, tokenID)
	}
	images[tokenID] = imageURL
}

// ClearImage removes a token's image. Only the token's creator can
// call it.
func ClearImage(cur realm, tokenID string) {
	if !cur.Previous().IsUserCall() {
		panic("ClearImage must be called directly by a user")
	}
	caller := cur.Previous().Address().String()
	if caller != mustCreator(tokenID) {
		panic("only the token creator can clear its image")
	}
	delete(images, tokenID)
	removeFromOrder(tokenID)
}

// GetImage returns a token's image URL, or "" if it has none. It
// panics "token not found" for unknown token IDs.
func GetImage(tokenID string) string {
	// Validate the token exists (GetToken panics otherwise).
	launchpad.GetToken(tokenID)
	return images[tokenID]
}

// ImageCount returns the number of tokens with an image set.
func ImageCount() int64 { return int64(len(images)) }

// Render renders the realm for gnoweb. Only numbers and token IDs
// are shown — never user-supplied text (no URLs).
func Render(path string) string {
	var b strings.Builder
	b.WriteString("# Erase Launchpad — Token Images\n\n")
	b.WriteString("Image registry for Erase Launchpad tokens. Images are set by each token's creator; tokens without an image show a generated gradient tile on the website.\n\n")
	b.WriteString("Tokens with images: " + strconv.FormatInt(ImageCount(), 10) + "\n\n")
	b.WriteString("## Tokens\n\n")
	for _, id := range imageOrder {
		b.WriteString("- Token #" + id + " has an image\n")
	}
	return b.String()
}
