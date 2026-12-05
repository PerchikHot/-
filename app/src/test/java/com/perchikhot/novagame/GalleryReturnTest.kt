package com.perchikhot.novagame

import android.content.Context
import android.os.Looper
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.ImageView
import android.widget.ScrollView
import java.io.File
import java.util.Base64
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowDialog

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [33])
class GalleryReturnTest {
    private fun View.childrenDeep(): Sequence<View> = sequence {
        yield(this@childrenDeep)
        if (this@childrenDeep is ViewGroup) {
            for (i in 0 until childCount) yieldAll(getChildAt(i).childrenDeep())
        }
    }

    @Test
    @Suppress("DEPRECATION")
    fun fullscreenTapAndBackKeepTheSameListScrollAndLoadedPhotos() {
        val context = RuntimeEnvironment.getApplication()
        val store = File(context.filesDir, "imported_images").apply { mkdirs() }
        val groups = context.getSharedPreferences("image_groups", Context.MODE_PRIVATE).edit()
        val syntheticPng = Base64.getDecoder().decode("iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAAAAADhZOFXAAAAU0lEQVR4AQFIALf/AKCgoKCgoKCgAKCgoKCgoKCgAKCgoKCgoKCgAKCgoKCgoKCgAKCgoKCgoKCgAKCgoKCgoKCgAKCgoKCgoKCgAKCgoKCgoKCgoJMoAVZ0MgMAAAAASUVORK5CYII=")
        repeat(25) { number ->
            val file = File(store, "image_%05d.png".format(number))
            file.writeBytes(syntheticPng)
            groups.putString(file.name, "Тестовые изображения")
        }
        assertTrue(groups.commit())
        val controller = Robolectric.buildActivity(GalleryActivity::class.java).setup()
        try {
            val activity = controller.get()
            val content = activity.findViewById<ViewGroup>(android.R.id.content)
            val list = content.getChildAt(0) as ScrollView
            list.childrenDeep().filterIsInstance<Button>()
                .single { it.text.toString() == "Открыть изображения (25)" }.performClick()
            list.childrenDeep().filterIsInstance<Button>()
                .single { it.text.toString().startsWith("Показать ещё 24 фото") }.performClick()
            val exact = View.MeasureSpec.EXACTLY
            list.measure(View.MeasureSpec.makeMeasureSpec(540, exact), View.MeasureSpec.makeMeasureSpec(350, exact))
            list.layout(0, 0, 540, 350)
            list.scrollTo(0, 600)
            val offset = list.scrollY
            assertTrue(offset > 0)
            val thumbnails = list.childrenDeep().filterIsInstance<ImageView>().filter { it.isClickable }.toList()
            assertEquals(25, thumbnails.size)

            repeat(2) { closeAction ->
                thumbnails.last().performClick()
                val dialog = ShadowDialog.getLatestDialog()
                assertNotNull(dialog)
                assertTrue(dialog.isShowing)
                assertSame(list, content.getChildAt(0))
                if (closeAction == 0) {
                    val full = dialog.window!!.decorView.findViewWithTag<ImageView>("gallery-fullscreen-photo")
                    assertTrue(full.performClick())
                } else {
                    dialog.onBackPressed()
                }
                shadowOf(Looper.getMainLooper()).idle()
                assertFalse(dialog.isShowing)
                assertSame(list, content.getChildAt(0))
                assertEquals(offset, list.scrollY)
                assertSame(thumbnails.last(), list.childrenDeep().filterIsInstance<ImageView>().last { it.isClickable })
            }
        } finally {
            controller.pause().stop().destroy()
        }
    }
}
