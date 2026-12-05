package com.perchikhot.novagame

import android.content.Intent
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
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [28])
class Match3MissionRecreationTest {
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

    @Test fun activeBoardGoalsAndMovesSurviveActivityRecreation() {
        Robolectric.buildActivity(MainActivity::class.java, startIntent()).setup().use { controller ->
            val oldActivity = controller.get()
            oldActivity.buttonBeginningWith("▶  1.").performClick()
            val oldBoard = oldActivity.board()
            val originalTiles = oldBoard.colors()
            val game = Match3Missions.Game(Match3Missions.levels.first())
            val first = game.hint()!!
            oldBoard.getChildAt(first.first).performClick()
            oldBoard.getChildAt(first.second).performClick()
            assertTrue(oldActivity.status().contains("Ходов осталось: 8"))
            assertNotEquals(originalTiles, oldBoard.colors())
            val expectedStatus = oldActivity.status()
            val expectedTiles = oldBoard.colors()

            controller.recreate()
            val restored = controller.get()
            assertNotSame(oldActivity, restored)
            assertEquals(expectedTiles, restored.board().colors())
            assertEquals(expectedStatus, restored.status())

            assertTrue(game.play(first.first, first.second).accepted)
            val second = game.hint()!!
            restored.board().getChildAt(second.first).performClick()
            restored.board().getChildAt(second.second).performClick()
            assertTrue(restored.status().contains("Ходов осталось: 7"))
        }
    }

    @Test fun returningFromAnUntouchedBoardDoesNotCreateAnAttempt() {
        Robolectric.buildActivity(MainActivity::class.java, startIntent()).setup().use { controller ->
            controller.get().buttonBeginningWith("▶  1.").performClick()
            controller.get().buttonBeginningWith("← СОХРАНИТЬ").performClick()
            controller.recreate()
            val activity = controller.get()
            assertNotNull(activity.buttonBeginningWith("▶  1."))
            assertFalse(activity.window.decorView.allViews().any { it is GridLayout })
        }
    }
}
