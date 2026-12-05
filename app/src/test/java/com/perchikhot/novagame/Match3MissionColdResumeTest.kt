package com.perchikhot.novagame

import android.content.Intent
import android.content.DialogInterface
import android.os.Looper
import java.io.File
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.GridLayout
import android.widget.TextView
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowAlertDialog

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [28])
class Match3MissionColdResumeTest {
    private fun View.allViews(): Sequence<View> = sequence {
        yield(this@allViews)
        if (this@allViews is ViewGroup) {
            for (i in 0 until childCount) yieldAll(getChildAt(i).allViews())
        }
    }

    private fun MainActivity.buttonBeginningWith(prefix: String): Button =
        window.decorView.allViews().filterIsInstance<Button>().first { it.text.startsWith(prefix) }

    private fun MainActivity.board(): GridLayout =
        window.decorView.allViews().filterIsInstance<GridLayout>().firstOrNull()
            ?: throw AssertionError("Recreated activity returned to mission menu instead of the active board")

    private fun MainActivity.status(): String =
        window.decorView.allViews().filterIsInstance<TextView>()
            .first { "Ходов осталось:" in it.text }.text.toString()

    private fun GridLayout.colors(): List<String> =
        (0 until childCount).map { (getChildAt(it) as Button).text.toString() }

    private fun startIntent() = Intent(RuntimeEnvironment.getApplication(), MainActivity::class.java)
        .putExtra("mode", "match3_missions")

    private fun MainActivity.hasContinue(): Boolean =
        window.decorView.allViews().filterIsInstance<Button>().any { it.text.startsWith("▶ ПРОДОЛЖИТЬ") }

    private fun MainActivity.playHint(game: Match3Missions.Game) {
        val hint = game.hint()!!
        board().getChildAt(hint.first).performClick()
        board().getChildAt(hint.second).performClick()
        assertTrue(game.play(hint.first, hint.second).accepted)
    }

    @Test fun coldStartOffersContinuationWithoutOpeningBoardUntilRequested() {
        var beforeTiles: List<String> = emptyList()
        var beforeStatus = ""
        val game = Match3Missions.Game(Match3Missions.levels.first())
        Robolectric.buildActivity(MainActivity::class.java, startIntent()).setup().use { controller ->
            val activity = controller.get()
            activity.buttonBeginningWith("▶  1.").performClick()
            activity.playHint(game)
            beforeStatus = activity.status()
            beforeTiles = activity.board().colors()
            assertTrue(beforeStatus.contains("Ходов осталось: 8"))
        }
        // A new activity receives no saved-instance Bundle (ordinary cold launch).
        Robolectric.buildActivity(MainActivity::class.java, startIntent()).setup().use { controller ->
            val activity = controller.get()
            assertFalse(activity.window.decorView.allViews().any { it is GridLayout })
            assertTrue("No continue button after cold launch", activity.hasContinue())
            activity.buttonBeginningWith("▶ ПРОДОЛЖИТЬ").performClick()
            assertEquals(beforeStatus, activity.status())
            assertEquals(beforeTiles, activity.board().colors())
        }
    }

    @Test fun victoryDoesNotReappearAsUnfinishedAndUnlocksNextMission() {
        val game = Match3Missions.Game(Match3Missions.levels.first())
        Robolectric.buildActivity(MainActivity::class.java, startIntent()).setup().use { controller ->
            val activity = controller.get()
            activity.buttonBeginningWith("▶  1.").performClick()
            while (game.outcome == Match3Missions.Outcome.PLAYING) activity.playHint(game)
            assertEquals(Match3Missions.Outcome.WON, game.outcome)
            assertTrue("Victory shows the counted swaps and best",
                activity.window.decorView.allViews().filterIsInstance<TextView>().any {
                    "Ходов сделано: ${game.movesUsed} • Рекорд: ${game.movesUsed}" in it.text
                })
        }
        Robolectric.buildActivity(MainActivity::class.java, startIntent()).setup().use { controller ->
            assertFalse(controller.get().hasContinue())
            assertTrue(controller.get().buttonBeginningWith("▶  2.").isEnabled)
            val completed = controller.get().buttonBeginningWith("✓  1.").text.toString()
            assertTrue("A cold launch restores best", "Рекорд: ${game.movesUsed} ход." in completed)
            assertFalse("The next level has no invented record",
                "Рекорд:" in controller.get().buttonBeginningWith("▶  2.").text)
        }
    }

    @Test fun worseReplayKeepsExistingMoveRecordAndARejectedSwapCannotEarnOne() {
        val prefs = RuntimeEnvironment.getApplication()
            .getSharedPreferences("match3_missions_v1", 0)
        val seed = Match3Missions.levels.first().seed
        val key = "best_accepted_swaps_$seed"
        prefs.edit().putInt("completed", 1).putInt(key, 1).commit()
        val game = Match3Missions.Game(Match3Missions.levels.first())
        Robolectric.buildActivity(MainActivity::class.java, startIntent()).setup().use { controller ->
            val activity = controller.get()
            activity.buttonBeginningWith("✓  1.").performClick()
            val board = activity.board()
            val same = game.board.indices.firstOrNull {
                it % 6 < 5 && game.board[it] == game.board[it+1]
            }
            if (same != null) {
                board.getChildAt(same).performClick()
                board.getChildAt(same+1).performClick()
                assertTrue("Ходов осталось: 9" in activity.status())
            }
            while (game.outcome == Match3Missions.Outcome.PLAYING) activity.playHint(game)
            assertTrue(game.movesUsed > 1)
        }
        assertEquals(1, prefs.getInt(key, 0))
        assertEquals(1, prefs.getInt("completed", 0))
    }

    private fun openMoveAndClose() {
        val game = Match3Missions.Game(Match3Missions.levels.first())
        Robolectric.buildActivity(MainActivity::class.java, startIntent()).setup().use { controller ->
            controller.get().buttonBeginningWith("▶  1.").performClick()
            controller.get().playHint(game)
        }
    }

    @Test fun cancelRestartKeepsSavedBoardAndConfirmedAbandonRemovesIt() {
        openMoveAndClose()
        Robolectric.buildActivity(MainActivity::class.java, startIntent()).setup().use { controller ->
            val activity = controller.get()
            activity.buttonBeginningWith("↻ НАЧАТЬ ЗАНОВО").performClick()
            ShadowAlertDialog.getLatestAlertDialog()
                .getButton(DialogInterface.BUTTON_NEGATIVE).performClick()
            shadowOf(Looper.getMainLooper()).idle()
            activity.buttonBeginningWith("▶ ПРОДОЛЖИТЬ").performClick()
            assertTrue(activity.status().contains("Ходов осталось: 8"))
            activity.buttonBeginningWith("← СОХРАНИТЬ").performClick()
            assertTrue(activity.hasContinue())
            activity.buttonBeginningWith("▶  1.").performClick()
            ShadowAlertDialog.getLatestAlertDialog()
                .getButton(DialogInterface.BUTTON_POSITIVE).performClick()
            shadowOf(Looper.getMainLooper()).idle()
            assertTrue(activity.status().contains("Ходов осталось: 9"))
        }
        Robolectric.buildActivity(MainActivity::class.java, startIntent()).setup().use { controller ->
            assertFalse(controller.get().hasContinue())
            assertTrue(controller.get().buttonBeginningWith("▶  1.").isEnabled)
        }
    }

    @Test fun missionExitButtonAndAndroidBackPreserveBoardMovesAndGoals() {
        val game = Match3Missions.Game(Match3Missions.levels.first())
        Robolectric.buildActivity(MainActivity::class.java, startIntent()).setup().use { controller ->
            val activity = controller.get()
            activity.buttonBeginningWith("▶  1.").performClick()
            activity.playHint(game)
            val after = activity.board().colors()
            val status = activity.status()
            activity.buttonBeginningWith("← СОХРАНИТЬ").performClick()
            assertTrue(activity.hasContinue())
            activity.buttonBeginningWith("▶ ПРОДОЛЖИТЬ").performClick()
            assertEquals(after, activity.board().colors())
            assertEquals(status, activity.status())
            activity.onBackPressed()
            assertFalse(activity.isFinishing)
            assertTrue(activity.hasContinue())
            activity.buttonBeginningWith("▶ ПРОДОЛЖИТЬ").performClick()
            assertEquals(after, activity.board().colors())
            assertEquals(status, activity.status())
        }
    }

    @Test fun confirmingRestartBeginsWithFullMovesAndOldCheckpointDoesNotReturn() {
        openMoveAndClose()
        Robolectric.buildActivity(MainActivity::class.java, startIntent()).setup().use { controller ->
            val activity = controller.get()
            activity.buttonBeginningWith("↻ НАЧАТЬ ЗАНОВО").performClick()
            ShadowAlertDialog.getLatestAlertDialog()
                .getButton(DialogInterface.BUTTON_POSITIVE).performClick()
            shadowOf(Looper.getMainLooper()).idle()
            assertTrue(activity.status().contains("Ходов осталось: 9"))
        }
        Robolectric.buildActivity(MainActivity::class.java, startIntent()).setup().use { controller ->
            assertFalse(controller.get().hasContinue())
        }
    }

    @Test fun incompatibleDiskRecordDoesNotResetCampaignOrOpenAnAttempt() {
        val ctx = RuntimeEnvironment.getApplication()
        ctx.getSharedPreferences("match3_missions_v1", 0).edit().putInt("completed", 1).commit()
        val file = File(ctx.noBackupFilesDir, Match3MissionCheckpoint.FILE_NAME)
        file.parentFile!!.mkdirs()
        file.writeText("v99:0:37")
        Robolectric.buildActivity(MainActivity::class.java, startIntent()).setup().use { controller ->
            val activity = controller.get()
            assertFalse(activity.hasContinue())
            assertTrue(activity.buttonBeginningWith("▶  2.").isEnabled)
            assertEquals("v99:0:37", file.readText())
        }
    }

    @Test fun failedCheckpointWriteWarnsButDoesNotAffectTheCurrentBoard() {
        val ctx = RuntimeEnvironment.getApplication()
        val file = File(ctx.noBackupFilesDir, Match3MissionCheckpoint.FILE_NAME)
        assertTrue(file.mkdirs())
        val sentinel = File(file, "keep").apply { writeText("not a checkpoint") }
        val game = Match3Missions.Game(Match3Missions.levels.first())
        Robolectric.buildActivity(MainActivity::class.java, startIntent()).setup().use { controller ->
            val activity = controller.get()
            activity.buttonBeginningWith("▶  1.").performClick()
            activity.playHint(game)
            assertTrue(activity.status().contains("Ходов осталось: 8"))
            assertTrue(activity.window.decorView.allViews().filterIsInstance<TextView>()
                .any { "Не удалось записать попытку" in it.text })
            activity.buttonBeginningWith("← СОХРАНИТЬ").performClick()
            assertTrue(activity.status().contains("Ходов осталось: 8"))
            activity.onBackPressed()
            assertFalse(activity.isFinishing)
            assertTrue(activity.status().contains("Ходов осталось: 8"))
            assertEquals("not a checkpoint", sentinel.readText())
        }
    }
}
