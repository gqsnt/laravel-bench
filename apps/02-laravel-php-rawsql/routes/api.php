<?php
declare(strict_types=1);

use App\Http\Controllers\Chirps;
use Illuminate\Routing\Middleware\SubstituteBindings;
use Illuminate\Support\Facades\Route;

Route::get('/health', fn () => response()->json(['ok' => true]))
    ->withoutMiddleware(SubstituteBindings::class);
Route::get('/api/v1/chirps', [Chirps::class, 'index']);
Route::get('/api/v1/chirps/{id}', [Chirps::class, 'show']);
Route::post('/api/v1/chirps', [Chirps::class, 'store']);
