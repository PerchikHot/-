package com.perchikhot.novagame

import android.util.AtomicFile
import java.io.File
import java.io.IOException

/** One bounded, versioned attempt kept in Android's private no-backup directory. */
internal class Match3MissionCheckpoint(path: File) {
    data class Attempt(val index: Int, val game: Match3Missions.Game)

    private val file = AtomicFile(path)

    // Both reads and writes run on the activity UI thread.
    private fun read(): String? {
        if (file.baseFile.isDirectory) return null
        return try {
            file.openRead().use { input ->
                val bytes = ByteArray(MAX_BYTES + 1)
                var count = 0
                while (count < bytes.size) {
                    val read = input.read(bytes, count, bytes.size - count)
                    if (read <= 0) break
                    count += read
                }
                if (count <= MAX_BYTES) String(bytes, 0, count, Charsets.UTF_8) else null
            }
        } catch (_: IOException) { null }
          catch (_: SecurityException) { null }
    }

    fun load(): Attempt? {
        val parts = read()?.split(':', limit = 3) ?: return null
        if (parts.size != 3 || parts[0] != VERSION) return null
        val index = parts[1].toIntOrNull() ?: return null
        val swaps = parts[2].split(',').map { it.toIntOrNull() ?: return null }.toIntArray()
        val game = Match3Missions.restore(index, swaps) ?: return null
        if (game.outcome != Match3Missions.Outcome.PLAYING) return null
        return Attempt(index, game)
    }

    fun save(index: Int, game: Match3Missions.Game): Boolean {
        val swaps = game.replayCheckpoint()
        if (game.outcome != Match3Missions.Outcome.PLAYING || swaps.isEmpty()) return false
        return write("$VERSION:$index:${swaps.joinToString(",")}")
    }

    fun clear(): Boolean = write("none")

    private fun write(value: String): Boolean {
        if (file.baseFile.isDirectory) return false
        return try {
            val stream = file.startWrite()
            try {
                stream.write(value.toByteArray(Charsets.UTF_8))
                file.finishWrite(stream)
            } catch (e: IOException) {
                file.failWrite(stream)
                throw e
            }
            // Some Android versions log failed renames instead of throwing.
            read() == value
        } catch (_: IOException) { false }
          catch (_: SecurityException) { false }
    }

    companion object {
        const val FILE_NAME = "match3-active-attempt"
        private const val MAX_BYTES = 128
        // Bump with changes to deterministic board generation or campaign definitions.
        private const val VERSION = "v1"
    }
}
