-- KEYS:
-- [1] Idempotency key
-- [2] Event stream
-- [3...] Leaderboard sorted sets

-- ARGV:
-- [1] Idempotency TTL
-- [2] Points (incremental score)
-- [3] Player ID
-- [4] SCORE_SHIFT
-- [5] MAX_SCORE
-- [6] MAX_BUCKET
-- [7] Event ID
-- [8] Game ID
-- [9] Timestamp
-- [10] Board keys JSON
-- [11...] Bucket and expiration pairs

local ttl = tonumber(ARGV[1])
local delta = tonumber(ARGV[2])
local shift = tonumber(ARGV[4])
local max_score = tonumber(ARGV[5])
local max_bucket = tonumber(ARGV[6])

local board_count = #KEYS - 2

-- Validate arguments before modifying Redis.

if not ttl or ttl <= 0 then
    return redis.error_reply("Invalid idempotency TTL")
end

if not delta or delta <= 0 then
    return redis.error_reply("Invalid points")
end

if not shift or shift <= 0 then
    return redis.error_reply("Invalid score shift")
end

if not max_score or max_score < 0 then
    return redis.error_reply("Invalid maximum score")
end

if not max_bucket or max_bucket < 0 then
    return redis.error_reply("Invalid maximum bucket")
end

if delta > max_score then
    return redis.error_reply("Points exceed maximum score")
end

if #ARGV ~= 10 + board_count * 2 then
    return redis.error_reply("Invalid leaderboard arguments")
end

if board_count < 1 then
    return redis.error_reply("No leaderboard keys supplied")
end

-- Validate bucket and expiration arguments.

for i = 1, board_count do

    local arg_index = 11 + (i - 1) * 2

    local bucket = tonumber(ARGV[arg_index])
    local expire_at = tonumber(ARGV[arg_index + 1])

    if not bucket or bucket < 0 or bucket > max_bucket then
        return redis.error_reply("Invalid leaderboard bucket")
    end

    if not expire_at or expire_at < 0 then
        return redis.error_reply("Invalid expiration")
    end
end

-- Validate Redis key types.

local marker_type = redis.call("TYPE", KEYS[1]).ok
local stream_type = redis.call("TYPE", KEYS[2]).ok

if marker_type ~= "none" and marker_type ~= "string" then
    return redis.error_reply("Invalid idempotency key type")
end

if stream_type ~= "none" and stream_type ~= "stream" then
    return redis.error_reply("Invalid event stream type")
end

for i = 3, #KEYS do

    local key_type = redis.call("TYPE", KEYS[i]).ok

    if key_type ~= "none" and key_type ~= "zset" then
        return redis.error_reply("Invalid leaderboard key type")
    end
end

-- Idempotency protection.

if not redis.call(
    "SET",
    KEYS[1],
    "1",
    "NX",
    "EX",
    ttl
) then
    return {0}
end

local out = {1}

-- Process each leaderboard.

for i = 3, #KEYS do

    local arg_index = 11 + (i - 3) * 2

    local bucket = tonumber(ARGV[arg_index])
    local expire_at = tonumber(ARGV[arg_index + 1])

    local current = redis.call(
        "ZSCORE",
        KEYS[i],
        ARGV[3]
    )

    local raw = 0

    if current then
        raw = math.floor(
            tonumber(current) / shift
        )
    end

    local new_raw = raw + delta

    if new_raw > max_score then
        new_raw = max_score
    end

    if new_raw < 0 then
        new_raw = 0
    end

    local encoded_score =
        new_raw * shift + (max_bucket - bucket)

    redis.call(
        "ZADD",
        KEYS[i],
        encoded_score,
        ARGV[3]
    )

    -- Expiration handling.

    if expire_at > 0 then

        redis.call(
            "EXPIREAT",
            KEYS[i],
            expire_at
        )

    else

        redis.call(
            "PERSIST",
            KEYS[i]
        )

    end

    -- Updated score.

    table.insert(out, new_raw)

    -- Updated rank.

    local rank = redis.call(
        "ZREVRANK",
        KEYS[i],
        ARGV[3]
    )

    table.insert(out, rank + 1)

end

-- Append accepted score event to Redis Stream.

redis.call(
    "XADD",
    KEYS[2],
    "*",
    "event_id", ARGV[7],
    "player_id", ARGV[3],
    "game_id", ARGV[8],
    "points", ARGV[2],
    "occurred_at", ARGV[9],
    "boards", ARGV[10]
)

return out
