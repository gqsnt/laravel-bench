package routes

import (
	"go.laravel.com/config"
	"go.laravel.com/routing"
	"go.laravel.com/web"

	"github.com/gqsnt/laravel-bench/apps/04-laravel-go-orm/handlers/chirps"
)

func API(route *routing.Router, _ *config.Config) {
	route.Get("/chirps", chirps.Index)
	route.Get("/chirps/{id}", chirps.Show)
	route.Post("/chirps", chirps.Store)
}

func Bare(route *routing.Router, _ *config.Config) {
	route.Get("/health", func(*web.Request) *web.Response {
		return web.JSON(map[string]bool{"ok": true})
	})
}
