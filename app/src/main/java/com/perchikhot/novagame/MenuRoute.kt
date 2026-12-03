package com.perchikhot.novagame

/** Route and scroll state for the launcher only, never game scores or gallery data. */
internal class MenuRoute {
    enum class Page { START, MODES, JOURNEY, PROTOTYPES, SHOP }
    data class Snapshot(val pages: List<String>, val scrolls: IntArray)
    private data class Entry(val page: Page, var scroll: Int = 0)
    private val entries = mutableListOf(Entry(Page.START))
    val current: Page get() = entries.last().page
    val scroll: Int get() = entries.last().scroll

    fun rememberScroll(offset: Int) {
        entries.last().scroll = offset.coerceAtLeast(0)
    }

    fun open(page: Page): Boolean {
        if (!canOpen(current, page)) return false
        entries.add(Entry(page))
        return true
    }

    fun back(): Boolean {
        if (entries.size == 1) return false
        entries.removeAt(entries.lastIndex)
        return true
    }

    fun snapshot() = Snapshot(entries.map { it.page.name }, entries.map { it.scroll }.toIntArray())

    companion object {
        private fun canOpen(from: Page, next: Page): Boolean = when (from) {
            Page.START -> next != Page.START
            Page.MODES, Page.JOURNEY -> next == Page.SHOP
            Page.SHOP, Page.PROTOTYPES -> false
        }

        fun restore(pages: List<String>?, scrolls: IntArray?): MenuRoute {
            if (pages == null || scrolls == null || pages.size != scrolls.size ||
                pages.size !in 1..3 || pages.first() != Page.START.name) return MenuRoute()
            val route = MenuRoute()
            route.rememberScroll(scrolls.first())
            for (i in 1 until pages.size) {
                val page = Page.entries.firstOrNull { it.name == pages[i] } ?: return MenuRoute()
                if (!route.open(page)) return MenuRoute()
                route.rememberScroll(scrolls[i])
            }
            return route
        }
    }
}
