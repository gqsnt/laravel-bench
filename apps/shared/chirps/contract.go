package chirps

import (
	"errors"
	"strconv"
	"strings"
	"time"
	"unicode/utf8"
)

type Author struct {
	ID     int64  `json:"id"`
	Name   string `json:"name"`
	Handle string `json:"handle"`
}

type Item struct {
	ID        int64  `json:"id"`
	Body      string `json:"body"`
	CreatedAt string `json:"created_at"`
	Author    Author `json:"author"`
}

type Page struct {
	Data       []Item `json:"data"`
	NextCursor *int64 `json:"next_cursor"`
}

func Paginate(items []Item, limit int) Page {
	page := Page{Data: items}
	if len(items) > limit {
		page.Data = items[:limit]
		page.NextCursor = &items[limit-1].ID
	}
	return page
}

func Timestamp(value time.Time) string {
	return value.UTC().Format(time.RFC3339)
}

func ID(value string) int64 {
	if value == "" || strings.IndexFunc(value, func(r rune) bool { return r < '0' || r > '9' }) >= 0 {
		return 0
	}
	id, err := strconv.ParseInt(value, 10, 64)
	if err != nil {
		return 0
	}
	return id
}

func Limit(value string) int {
	if strings.HasPrefix(value, "+") {
		return 20
	}
	limit, err := strconv.ParseInt(value, 10, 64)
	if err != nil && !errors.Is(err, strconv.ErrRange) {
		return 20
	}
	return int(max(1, min(50, limit)))
}

func ValidBody(body string) bool {
	return body != "" && utf8.ValidString(body) && utf8.RuneCountInString(body) <= 280 && !strings.ContainsRune(body, 0)
}
