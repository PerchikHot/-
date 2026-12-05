package com.perchikhot.novagame

import kotlin.random.Random

/** Move-limited color collection missions. These rules do not change Arcade or Endless. */
internal object Match3Missions {
    const val SIDE = 6
    const val COLORS = 5
    private const val CELLS = SIDE * SIDE

    data class Level(val title: String, val moves: Int, val goals: Map<Int, Int>, val seed: Int)
    data class Move(val accepted: Boolean, val waves: Int = 0, val shuffled: Boolean = false)
    enum class Outcome { PLAYING, WON, LOST }

    val levels = listOf(
        Level("Кристальный маяк", 9, mapOf(0 to 12), 5824),
        Level("Двойная орбита", 12, mapOf(1 to 12, 3 to 12), 9151),
        Level("Звёздный разлом", 14, mapOf(0 to 14, 2 to 14, 4 to 14), 27492)
    )

    fun advance(completed: Int, played: Int, result: Outcome): Int {
        val count = completed.coerceIn(0, levels.size)
        return if (result == Outcome.WON && played == count && played in levels.indices) count + 1 else count
    }

    fun bestMoves(levelIndex: Int, previous: Int?, game: Game): Int? {
        val level = levels.getOrNull(levelIndex) ?: return null
        val old = previous?.takeIf { it in 1..level.moves }
        if (game.outcome != Outcome.WON) return old
        val used = game.movesUsed
        return if (used in 1..level.moves) minOf(old ?: used, used) else old
    }

    /** Replay only accepted swaps so board, totals, moves and RNG continuation stay identical. */
    fun restore(levelIndex: Int, swaps: IntArray): Game? {
        val level = levels.getOrNull(levelIndex) ?: return null
        if (swaps.size > level.moves) return null
        val game = Game(level)
        for (swap in swaps) {
            if (swap !in 0 until CELLS*CELLS || !game.play(swap / CELLS, swap % CELLS).accepted)
                return null
        }
        return game
    }

    fun matches(board: List<Int>): Set<Int> {
        val result = linkedSetOf<Int>()
        for (row in 0 until SIDE) for (col in 0 until SIDE) {
            val at = row * SIDE + col
            if (col + 2 < SIDE && board[at] == board[at+1] && board[at] == board[at+2])
                result += listOf(at, at+1, at+2)
            if (row + 2 < SIDE && board[at] == board[at+SIDE] && board[at] == board[at+SIDE*2])
                result += listOf(at, at+SIDE, at+SIDE*2)
        }
        return result
    }

    private fun adjacent(a: Int, b: Int): Boolean =
        a in 0 until SIDE*SIDE && b in 0 until SIDE*SIDE &&
            kotlin.math.abs(a/SIDE - b/SIDE) + kotlin.math.abs(a%SIDE - b%SIDE) == 1

    private fun MutableList<Int>.swap(a: Int, b: Int) {
        val first = this[a]
        this[a] = this[b]
        this[b] = first
    }

    private fun candidates(board: MutableList<Int>) = sequence {
        for (a in board.indices) for (b in listOf(a+1, a+SIDE)) {
            if (!adjacent(a, b) || board[a] == board[b]) continue
            board.swap(a,b)
            val matched = matches(board).map { board[it] }
            board.swap(a,b)
            if (matched.isNotEmpty()) yield((a to b) to matched)
        }
    }

    class Game(private val level: Level) {
        private val random = Random(level.seed)
        private var tiles: MutableList<Int> = freshBoard()
        private val totals = IntArray(COLORS)
        private val acceptedSwaps = mutableListOf<Int>()

        val movesUsed: Int get() = acceptedSwaps.size
        fun replayCheckpoint(): IntArray = acceptedSwaps.toIntArray()

        val board: List<Int> get() = tiles.toList()
        val collected: List<Int> get() = totals.toList()
        var movesLeft: Int = level.moves
            private set
        var outcome: Outcome = Outcome.PLAYING
            private set

        private fun freshBoard(): MutableList<Int> {
            repeat(32) {
                val trial = MutableList(SIDE*SIDE) { -1 }
                for (index in trial.indices) {
                    val choices = (0 until COLORS).filterNot { value ->
                        (index % SIDE >= 2 && trial[index-1] == value && trial[index-2] == value) ||
                            (index >= SIDE*2 && trial[index-SIDE] == value && trial[index-SIDE*2] == value)
                    }
                    trial[index] = choices[random.nextInt(choices.size)]
                }
                if (candidates(trial).any()) return trial
            }
            // Deterministic no-match fallback with a legal swap (2 ↔ 8).
            return MutableList(SIDE*SIDE) { ((it/SIDE) + it%SIDE) % COLORS }.apply {
                this[1]=0; this[2]=1; this[8]=0
            }
        }

        fun hint(): Pair<Int,Int>? {
            if (outcome != Outcome.PLAYING) return null
            return candidates(tiles).maxByOrNull { (_, stones) ->
                val immediate = level.goals.entries.sumOf { (color, target) ->
                    minOf(stones.count { it == color }, (target - totals[color]).coerceAtLeast(0))
                }
                immediate*100 + stones.size
            }?.first
        }

        fun play(a: Int, b: Int): Move {
            if (outcome != Outcome.PLAYING || !adjacent(a,b) || tiles[a] == tiles[b]) return Move(false)
            tiles.swap(a,b)
            var matched = matches(tiles)
            if (matched.isEmpty()) {
                tiles.swap(a,b)
                return Move(false)
            }
            movesLeft--
            var waves = 0
            while (matched.isNotEmpty() && waves < 24) {
                matched.forEach { totals[tiles[it]]++ }
                for (col in 0 until SIDE) {
                    var next = SIDE-1
                    for (row in SIDE-1 downTo 0) {
                        val from = row*SIDE + col
                        if (from !in matched) tiles[next--*SIDE+col] = tiles[from]
                    }
                    while (next >= 0) tiles[next--*SIDE+col] = random.nextInt(COLORS)
                }
                waves++
                matched = matches(tiles)
            }
            outcome = when {
                level.goals.all { (color, count) -> totals[color] >= count } -> Outcome.WON
                movesLeft == 0 -> Outcome.LOST
                else -> Outcome.PLAYING
            }
            val reshuffle = matched.isNotEmpty() ||
                (outcome == Outcome.PLAYING && candidates(tiles).none())
            if (reshuffle) tiles = freshBoard()
            acceptedSwaps += a * CELLS + b
            return Move(true, waves, reshuffle)
        }
    }
}
