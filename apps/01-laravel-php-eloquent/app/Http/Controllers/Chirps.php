<?php
declare(strict_types=1);

namespace App\Http\Controllers;

use App\Http\Requests\StoreChirp;
use App\Http\Resources\ChirpResource;
use App\Models\Chirp;
use Contract;
use Illuminate\Database\QueryException;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;

final class Chirps
{
    public function index(Request $request): JsonResponse
    {
        $limit = Contract::limit($request->query('limit'));
        $cursor = Contract::id($request->query('cursor'));
        $chirps = Chirp::with('author')->orderByDesc('id')->limit($limit + 1);
        if ($cursor !== null) {
            $chirps->where('id', '<', $cursor);
        }
        $items = ChirpResource::collection($chirps->get())->resolve($request);
        return response()->json(Contract::page($items, $limit));
    }

    public function show(Request $request, string $id): JsonResponse
    {
        $id = Contract::id($id);
        $chirp = $id === null ? null : Chirp::with('author')->find($id);
        return $chirp === null
            ? response()->json(['error' => 'not_found'], 404)
            : new ChirpResource($chirp)->response();
    }

    public function store(StoreChirp $request): JsonResponse
    {
        try {
            $chirp = Chirp::create($request->validated());
        } catch (QueryException $error) {
            if ($error->getCode() !== '23503') {
                throw $error;
            }
            return response()->json(['error' => 'validation'], 422);
        }
        return new ChirpResource($chirp->load('author'))->response()->setStatusCode(201);
    }
}
