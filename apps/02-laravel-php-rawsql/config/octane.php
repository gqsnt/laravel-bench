<?php

return [
    'task_workers' => 0,
    'tick' => false,
    'swoole' => [
        'options' => [
            'reactor_num' => 1,
            'http_compression' => false,
            'open_tcp_nodelay' => true,
            'log_level' => SWOOLE_LOG_WARNING,
        ],
    ],
];
