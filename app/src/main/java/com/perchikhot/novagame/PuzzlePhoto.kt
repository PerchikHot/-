package com.perchikhot.novagame

/** Keep an explicitly picked gallery photo separate from menu puzzle progress. */
internal object PuzzlePhoto {
    const val EXTRA_URI = "com.perchikhot.novagame.PUZZLE_PHOTO_URI"

    data class Loaded<T>(val uri: String, val image: T, val resumed: PuzzleSession.Round?)

    fun checkpointKey(selected: String?): String =
        if (selected == null) "round_v1" else "gallery_round_v1"

    fun <T> load(
        selected: String?,
        restored: PuzzleSession.Round?,
        decode: (String) -> T?,
        randomUri: () -> String?
    ): Loaded<T>? {
        if (selected != null) {
            val image = decode(selected) ?: return null
            val resume = restored?.takeIf {
                it.uri == selected && PuzzleSession.canResume(it, imageReadable = true)
            }
            return Loaded(selected, image, resume)
        }
        if (restored != null) {
            val image = decode(restored.uri)
            if (image != null && PuzzleSession.canResume(restored, imageReadable = true)) {
                return Loaded(restored.uri, image, restored)
            }
        }
        val uri = randomUri() ?: return null
        val image = decode(uri) ?: return null
        return Loaded(uri, image, null)
    }
}
