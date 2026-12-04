package bootstrap

import (
	laravel "go.laravel.com"
	"go.laravel.com/db"
	"go.laravel.com/db/postgres"

	"github.com/gqsnt/laravel-bench/apps/04-laravel-go-orm/routes"
)

func Options() laravel.Options {
	return laravel.Options{
		Routes: laravel.Routes{
			API:       routes.API,
			APIPrefix: "/api/v1",
			Bare:      routes.Bare,
		},
		Drivers: []db.Driver{postgres.Driver},
	}
}
