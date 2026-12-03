package com.perchikhot.novagame

import com.perchikhot.novagame.MenuRoute.Page.*
import org.junit.Assert.*
import org.junit.Test

class MenuRouteTest {
    @Test fun shopReturnsToTheScreenItWasOpenedFromAndRestoresItsScroll() {
        for (parent in listOf(START, MODES, JOURNEY)) {
            val route = MenuRoute()
            if (parent != START) assertTrue(route.open(parent))
            route.rememberScroll(260)
            assertTrue(route.open(SHOP))
            assertEquals(0, route.scroll)
            route.rememberScroll(840)
            assertTrue(route.back())
            assertEquals(parent, route.current)
            assertEquals(260, route.scroll)
        }
    }

    @Test fun recreatingActivityInNestedShopPreservesCurrentScreenAndItsParents() {
        val before = MenuRoute()
        before.rememberScroll(51)
        assertTrue(before.open(MODES))
        before.rememberScroll(580)
        assertTrue(before.open(SHOP))
        before.rememberScroll(340)
        val state = before.snapshot()
        val after = MenuRoute.restore(state.pages, state.scrolls)
        assertEquals(SHOP, after.current)
        assertEquals(340, after.scroll)
        assertTrue(after.back())
        assertEquals(MODES, after.current)
        assertEquals(580, after.scroll)
        assertTrue(after.back())
        assertEquals(START, after.current)
        assertEquals(51, after.scroll)
        assertFalse(after.back())
    }

    @Test fun refreshDoesNotCreateADuplicateShopEntryAndReopenStartsAtTop() {
        val route = MenuRoute()
        assertTrue(route.open(JOURNEY))
        assertTrue(route.open(SHOP))
        route.rememberScroll(99)
        assertFalse(route.open(SHOP))
        assertEquals(99, route.scroll)
        assertTrue(route.back())
        assertTrue(route.open(SHOP))
        assertEquals(0, route.scroll)
    }

    @Test fun malformedSavedRouteStartsAtRoot() {
        for (pages in listOf(listOf("SHOP"), listOf("START","MISSING"),
            listOf("START","PROTOTYPES","SHOP"), listOf("START","SHOP","SHOP"))) {
            val route = MenuRoute.restore(pages, IntArray(pages.size))
            assertEquals(START, route.current)
            assertFalse(route.back())
        }
        assertEquals(START, MenuRoute.restore(listOf("START","MODES"), intArrayOf(0)).current)
    }
}
