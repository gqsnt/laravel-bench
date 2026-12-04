<?php
declare(strict_types=1);

require __DIR__ . '/../shared/php/Contract.php';

use Swoole\Database\PDOConfig;
use Swoole\Database\PDOPool;
use Swoole\Http\Request;
use Swoole\Http\Response;
use Swoole\Http\Server;

Swoole\Runtime::enableCoroutine(SWOOLE_HOOK_ALL);
$server = new Server('127.0.0.1', 8080, SWOOLE_BASE);
$server->set([
    'reactor_num' => 1,
    'worker_num' => 2,
    'http_compression' => false,
    'open_tcp_nodelay' => true,
    'max_wait_time' => 5,
    'log_level' => SWOOLE_LOG_WARNING,
]);

$pool = null;
$server->on('WorkerStart', static function () use (&$pool): void {
    $config = (new PDOConfig())
        ->withDriver('pgsql')
        ->withHost(getenv('PGHOST'))
        ->withPort((int) getenv('PGPORT'))
        ->withDbname(getenv('PGDATABASE'))
        ->withUsername(getenv('PGUSER'))
        ->withPassword(getenv('PGPASSWORD') ?: '')
        ->withOptions([
            PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
            PDO::ATTR_EMULATE_PREPARES => false,
        ]);
    // Swoole pools are process-local. Two workers share a budget of 20 connections.
    $pool = new PDOPool($config, 10);
});
$server->on('WorkerStop', static function () use (&$pool): void {
    $pool?->close();
});

function query(PDOPool $pool, string $sql, array $parameters): array
{
    $pdo = $pool->get();
    try {
        $statement = $pdo->prepare(Contract::sql($sql));
        $statement->execute($parameters);
        $rows = $statement->fetchAll(PDO::FETCH_OBJ);
        $statement->closeCursor();
        return $rows;
    } finally {
        unset($statement);
        $pool->put($pdo);
    }
}

function respond(Response $response, int $status, array $data): void
{
    $response->status($status);
    $response->end(json_encode($data, JSON_THROW_ON_ERROR | JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES));
}

$server->on('Request', static function (Request $request, Response $response) use (&$pool): void {
    $response->header('Content-Type', 'application/json');
    $method = $request->server['request_method'];
    $path = $request->server['request_uri'];
    if ($method === 'GET' && $path === '/health') {
        respond($response, 200, ['ok' => true]);
        return;
    }

    try {
        if ($path === '/api/v1/chirps' && $method === 'GET') {
            $limit = Contract::limit($request->get['limit'] ?? null);
            $cursor = Contract::id($request->get['cursor'] ?? null);
            $rows = $cursor === null
                ? query($pool, 'feed', [$limit + 1])
                : query($pool, 'feed_cursor', [$cursor, $limit + 1]);
            respond($response, 200, Contract::page(array_map(Contract::item(...), $rows), $limit));
            return;
        }

        if ($path === '/api/v1/chirps' && $method === 'POST') {
            $input = json_decode($request->rawContent(), true);
            $author = $input['author_id'] ?? null;
            $body = Contract::trimBody($input['body'] ?? null);
            if (!is_int($author) || $author < 1 || !Contract::validBody($body)) {
                respond($response, 422, ['error' => 'validation']);
                return;
            }
            $rows = query($pool, 'create', [$author, $body]);
            respond($response, 201, Contract::item($rows[0]));
            return;
        }

        if ($method === 'GET' && preg_match('~\A/api/v1/chirps/([^/]+)\z~D', $path, $parts)) {
            $id = Contract::id(rawurldecode($parts[1]));
            $rows = $id === null ? [] : query($pool, 'detail', [$id]);
            if ($rows !== []) {
                respond($response, 200, Contract::item($rows[0]));
                return;
            }
        }
        respond($response, 404, ['error' => 'not_found']);
    } catch (PDOException $error) {
        if ($error->getCode() === '23503') {
            respond($response, 422, ['error' => 'validation']);
            return;
        }
        error_log((string) $error);
        respond($response, 500, ['error' => 'server_error']);
    }
});
$server->start();
