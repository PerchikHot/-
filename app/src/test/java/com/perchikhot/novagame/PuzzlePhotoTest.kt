package com.perchikhot.novagame

import org.junit.Assert.*
import org.junit.Test

class PuzzlePhotoTest {
    private val picked = "content://test/synthetic-picked"
    private val older = "file:///synthetic/saved.png"
    private val random = "file:///synthetic/random.png"
    private fun round(uri: String) =
        PuzzleSession.Round(uri, listOf(0,1,2,3,4,5,6,8,7), 3, 0)

    @Test fun selectedPhotoReplacesDifferentPhotoWithoutLoadingItOrFallingBack() {
        val loadCalls = mutableListOf<String>()
        val result = PuzzlePhoto.load(picked, round(older), {
            loadCalls.add(it); "decoded:$it"
        }, { fail("A gallery choice must not load a random photo"); random })
        assertEquals(listOf(picked), loadCalls)
        assertEquals("decoded:$picked", result?.image)
        assertEquals(picked, result?.uri)
        assertNull(result?.resumed)
    }

    @Test fun inaccessibleSelectedPhotoDoesNotStartDifferentPuzzle() {
        assertNull(PuzzlePhoto.load<String>(picked, round(older), { null }, {
            fail("Broken gallery choice must be reported, not substituted"); random
        }))
    }

    @Test fun openingSameSelectedPhotoResumesIt() {
        val expected = round(picked)
        val result = PuzzlePhoto.load(picked, expected, { "decoded:$it" }, {
            fail("A gallery choice must not load a random photo"); random
        })
        assertEquals(expected, result?.resumed)
    }

    @Test fun menuStillResumesSavedPhotoAndFallsBackIfItWasRemoved() {
        val saved = round(older)
        assertEquals(saved, PuzzlePhoto.load(null, saved, { "decoded:$it" }, {
            fail("Readable saved round must not be replaced"); random
        })?.resumed)
        val fallback = PuzzlePhoto.load(null, saved, {
            if (it == older) null else "decoded:$it"
        }, { random })
        assertEquals(random, fallback?.uri)
        assertNull(fallback?.resumed)
    }

    @Test fun galleryAndMenuNeverShareACheckpointKey() {
        assertEquals("round_v1", PuzzlePhoto.checkpointKey(null))
        assertNotEquals(PuzzlePhoto.checkpointKey(null), PuzzlePhoto.checkpointKey(picked))
    }
}
