<?php
declare(strict_types=1);

namespace App\Http\Controllers;

use Contract;
use Illuminate\Database\QueryException;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;

final class Chirps
{
    public function index(Request $request): JsonResponse
    {
        $limit = Contract::limit($request->query('limit'));
        $cursor = Contract::id($request->query('cursor'));
        $rows = $cursor === null
            ? DB::select(Contract::sql('feed'), [$limit + 1])
            : DB::select(Contract::sql('feed_cursor'), [$cursor, $limit + 1]);
        return response()->json(Contract::page(array_map(Contract::item(...), $rows), $limit));
    }

    public function show(string $id): JsonResponse
    {
        $id = Contract::id($id);
        $row = $id === null ? null : DB::selectOne(Contract::sql('detail'), [$id]);
        return $row === null
            ? response()->json(['error' => 'not_found'], 404)
            : response()->json(Contract::item($row));
    }

    public function store(Request $request): JsonResponse
    {
        $author = $request->json('author_id');
        $body = Contract::trimBody($request->json('body'));
        if (!is_int($author) || $author < 1 || !Contract::validBody($body)) {
            return response()->json(['error' => 'validation'], 422);
        }

        try {
            $row = DB::selectOne(Contract::sql('create'), [$author, $body]);
        } catch (QueryException $error) {
            if ($error->getCode() !== '23503') {
                throw $error;
            }
            return response()->json(['error' => 'validation'], 422);
        }
        return response()->json(Contract::item($row), 201);
    }
}
