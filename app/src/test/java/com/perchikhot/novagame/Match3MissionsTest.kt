package com.perchikhot.novagame

import org.junit.Assert.*
import org.junit.Test

class Match3MissionsTest {
    @Test fun eachMissionStartsWithADistinctPlayableBoardAndNoFreeMatches() {
        val boards = Match3Missions.levels.map { level ->
            val game = Match3Missions.Game(level)
            assertTrue(Match3Missions.matches(game.board).isEmpty())
            assertNotNull(game.hint())
            assertEquals(level.moves, game.movesLeft)
            assertTrue(game.collected.all { it == 0 })
            assertEquals(game.board, Match3Missions.Game(level).board)
            game.board
        }
        assertEquals(boards.size, boards.toSet().size)
    }

    @Test fun invalidSwapDoesNotChangeTheBoardOrUseAMove() {
        val level = Match3Missions.levels.first()
        val game = Match3Missions.Game(level)
        val before = game.board
        assertFalse(game.play(5, 6).accepted) // row wrap
        val same = game.board.indices.first { it % 6 < 5 && game.board[it] == game.board[it+1] }
        assertFalse(game.play(same, same + 1).accepted)
        assertEquals(before, game.board)
        assertEquals(level.moves, game.movesLeft)
    }

    @Test fun lastMoveWinBeatsMoveLimitAndFurtherSwapsCannotChangeResult() {
        val template = Match3Missions.Level("Test", 1, mapOf(0 to 1), 1337)
        val sample = Match3Missions.Game(template)
        val swap = sample.hint()!!
        val matched = Match3Missions.matches(sample.board.toMutableList().apply {
            this[swap.first] = this[swap.second].also { this[swap.second] = this[swap.first] }
        })
        val swapped = sample.board.toMutableList().apply {
            this[swap.first] = this[swap.second].also { this[swap.second] = this[swap.first] }
        }
        val game = Match3Missions.Game(template.copy(goals=mapOf(swapped[matched.first()] to 1)))
        assertTrue(game.play(swap.first, swap.second).accepted)
        assertEquals(0, game.movesLeft)
        assertEquals(Match3Missions.Outcome.WON, game.outcome)
        assertFalse(game.play(swap.first, swap.second).accepted)
    }

    @Test fun lossLocksTheBoardAndRetryRestoresSameChallenge() {
        val template = Match3Missions.Level("Test", 1, mapOf(0 to 999), 1337)
        val game = Match3Missions.Game(template)
        val before = game.board
        val move = game.hint()!!
        assertTrue(game.play(move.first, move.second).accepted)
        assertEquals(Match3Missions.Outcome.LOST, game.outcome)
        assertNull(game.hint())
        val retry = Match3Missions.Game(template)
        assertEquals(before, retry.board)
        assertEquals(1, retry.movesLeft)
    }

    @Test fun finishedCampaignReplaysNeverEraseProgressAndLockedWinsAreIgnored() {
        val won = Match3Missions.Outcome.WON
        assertEquals(0, Match3Missions.advance(0, 0, Match3Missions.Outcome.LOST))
        assertEquals(0, Match3Missions.advance(0, 1, won))
        assertEquals(1, Match3Missions.advance(0, 0, won))
        assertEquals(2, Match3Missions.advance(2, 0, won))
        assertEquals(Match3Missions.levels.size, Match3Missions.advance(
            Match3Missions.levels.lastIndex, Match3Missions.levels.lastIndex, won))
    }

    @Test fun allPublishedMissionsAreWinnableWithTheBuiltInGoalSeekingHints() {
        Match3Missions.levels.forEach { level ->
            val game = Match3Missions.Game(level)
            repeat(level.moves) {
                if (game.outcome == Match3Missions.Outcome.PLAYING) {
                    val move = game.hint()!!
                    assertTrue(game.play(move.first, move.second).accepted)
                    assertTrue(Match3Missions.matches(game.board).isEmpty())
                }
            }
            assertEquals(level.title, Match3Missions.Outcome.WON, game.outcome)
        }
    }

    @Test fun checkpointRestoresExactBoardAndNextCascadeWithoutChangingTheOriginal() {
        for ((index, level) in Match3Missions.levels.withIndex()) {
            val playing = Match3Missions.Game(level)
            assertFalse(playing.play(0, 0).accepted)
            val first = playing.hint()!!
            assertTrue(playing.play(first.first, first.second).accepted)
            val snapshot = playing.replayCheckpoint()
            assertEquals(1, snapshot.size)
            val resumed = requireNotNull(Match3Missions.restore(index, snapshot))
            assertEquals(playing.board, resumed.board)
            assertEquals(playing.collected, resumed.collected)
            assertEquals(playing.movesLeft, resumed.movesLeft)
            assertEquals(playing.outcome, resumed.outcome)
            assertEquals(playing.hint(), resumed.hint())
            val second = playing.hint()
            if (second != null) {
                val movesBefore = playing.movesLeft
                assertTrue(resumed.play(second.first, second.second).accepted)
                assertEquals(movesBefore, playing.movesLeft)
                assertTrue(playing.play(second.first, second.second).accepted)
                assertEquals(playing.board, resumed.board)
                assertEquals(playing.collected, resumed.collected)
                assertEquals(playing.outcome, resumed.outcome)
            }
        }
    }

    @Test fun malformedReplayIsRejectedWithoutOpeningAnInvalidMission() {
        assertNull(Match3Missions.restore(-1, intArrayOf()))
        assertNull(Match3Missions.restore(0, intArrayOf(-1)))
        assertNull(Match3Missions.restore(0, intArrayOf(0)))
        assertNull(Match3Missions.restore(0, IntArray(Match3Missions.levels.first().moves + 1)))
    }
}
