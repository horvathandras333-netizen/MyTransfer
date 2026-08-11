package com.mytransfer.android

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ShareTest {
    @Test fun `route accepts get and head downloads only`() {
        assertEquals("abc", ShareRoutes.tokenFromPath("GET", "/download/abc"))
        assertEquals("abc", ShareRoutes.tokenFromPath("HEAD", "/download/abc?ignored=yes"))
        assertNull(ShareRoutes.tokenFromPath("POST", "/download/abc"))
        assertNull(ShareRoutes.tokenFromPath("GET", "/download/a/b"))
    }

    @Test fun `share expires at its deadline`() {
        val share = Share("id", "token", "uri", "name", 1, 10, 20)
        assertFalse(share.isExpired(19))
        assertTrue(share.isExpired(20))
    }
}
