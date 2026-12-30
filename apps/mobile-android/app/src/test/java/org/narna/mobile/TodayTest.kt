package org.narna.mobile

import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.Json
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Before
import org.junit.Test
import org.narna.mobile.data.MemoryStore
import org.narna.mobile.data.ShopApi
import org.narna.mobile.data.Today
import org.narna.mobile.data.arr
import org.narna.mobile.data.get
import org.narna.mobile.data.loadToday
import org.narna.mobile.data.openSharedApps
import org.narna.mobile.data.str
import org.narna.mobile.data.widgetRoute

class TodayTest {
    private lateinit var server: MockWebServer
    private val store = MemoryStore()
    private lateinit var api: ShopApi

    @Before fun setUp() {
        server = MockWebServer()
        server.start()
        api = ShopApi(server.url("/").toString(), { store.apiKey })
    }

    @After fun tearDown() { server.shutdown() }

    private fun answer(body: String, code: Int = 200) = server.enqueue(MockResponse().setResponseCode(code).setBody(body))

    @Test fun countsForTheWidget() = runTest {
        store.apiKey = "k"
        store.selectedShopId = 7
        answer("""{"shop":{"name":"Tiệm bánh"},"new_orders":2,"needs_human":3}""")
        answer("""{"approvals":[{"status":"pending"},{"status":"approved"}]}""")
        assertEquals(Today("Tiệm bánh", 2, 3, 1), loadToday(api, store))
        assertEquals("/v1/shop/shops/7", server.takeRequest().path)
    }

    @Test fun staffWithoutApprovalsStillSeeTheRest() = runTest {
        store.apiKey = "nana_m_x"
        store.selectedShopId = 7
        answer("""{"shop":{"name":"A"},"new_orders":1,"needs_human":0}""")
        answer("""{"detail":"no"}""", 403)
        assertEquals(Today("A", 1, 0, 0), loadToday(api, store))
    }

    @Test fun signedOutAsksNothing() = runTest {
        assertNull(loadToday(api, store))
        assertEquals(0, server.requestCount)
    }

    @Test fun onlyKnownScreensOpen() {
        assertEquals("orders", widgetRoute("orders"))
        assertNull(widgetRoute("module/security"))
        assertNull(widgetRoute(null))
    }

    @Test fun onlyOpenNarnaLinksBecomeIcons() {
        val apps = Json.parseToJsonElement(
            """{"apps":[{"id":"1","status":"on","url":"https://narna.org/a/abcDEF12_-34"},{"id":"2","status":"off","url":"https://narna.org/a/abcDEF12_-34"},
            {"id":"3","status":"on","url":"https://evil.example/a/abcDEF12_-34"},{"id":"4","status":"on","url":"intent://x"}]}""",
        )["apps"].arr
        assertEquals(listOf("1"), openSharedApps(apps).map { it["id"].str })
    }
}
