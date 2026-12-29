package org.narna.mobile

import kotlinx.coroutines.test.runTest
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test
import org.narna.mobile.data.ApiError
import org.narna.mobile.data.MemoryStore
import org.narna.mobile.data.Phase
import org.narna.mobile.data.ShopApi
import org.narna.mobile.data.ShopSession

class ShopApiTest {
    private lateinit var server: MockWebServer
    private val store = MemoryStore()
    private lateinit var api: ShopApi

    @Before fun setUp() {
        server = MockWebServer()
        server.start()
        api = ShopApi(server.url("/").toString(), { store.apiKey })
    }

    @After fun tearDown() { server.shutdown() }

    private fun json(body: String, code: Int = 200) = MockResponse().setResponseCode(code).setHeader("Content-Type", "application/json").setBody(body)

    @Test fun sendsBearerKeyAndReadsTasks() = runTest {
        store.apiKey = "uap_live_test"
        server.enqueue(json("""{"tasks":[{"id":1,"title":"Gọi khách","status":"open"}]}"""))
        val tasks = api.tasks(5)
        assertEquals(1, tasks.size)
        val req = server.takeRequest()
        assertEquals("/v1/shop/shops/5/tasks", req.path)
        assertEquals("Bearer uap_live_test", req.getHeader("Authorization"))
    }

    @Test fun signupSendsShopProductWithoutAuth() = runTest {
        server.enqueue(json("""{"apiKey":"uap_live_new"}"""))
        val key = api.signUp("a@b.vn", "An", "secret123")
        assertEquals("uap_live_new", key)
        val req = server.takeRequest()
        assertEquals(null, req.getHeader("Authorization"))
        assertTrue(req.body.readUtf8().contains("\"product\":\"shop\""))
    }

    @Test fun unauthorizedMapsToError() = runTest {
        store.apiKey = "uap_live_old"
        server.enqueue(json("""{"detail":"bad key"}""", 401))
        try { api.shops(); fail("expected error") } catch (e: ApiError.Unauthorized) { /* ok */ }
    }

    @Test fun serverErrorKeepsDetail() = runTest {
        store.apiKey = "k"
        server.enqueue(json("""{"detail":"Hết lượt","code":"plan_limit"}""", 402))
        try { api.chat(1, "hi"); fail("expected error") } catch (e: ApiError.Server) {
            assertEquals("Hết lượt", e.message)
            assertTrue(e.isPlanLimit)
        }
    }

    @Test fun decideSendsStatus() = runTest {
        store.apiKey = "k"
        server.enqueue(json("""{"approval":{"id":3,"status":"approved"}}"""))
        api.decide(2, "3", approved = true)
        val req = server.takeRequest()
        assertEquals("POST", req.method)
        assertEquals("/v1/shop/shops/2/approvals/3/decide", req.path)
        assertTrue(req.body.readUtf8().contains("\"status\":\"approved\""))
    }

    @Test fun sessionPicksSavedShopAndRole() = runTest {
        store.apiKey = "nana_m_staff"
        store.selectedShopId = 9
        server.enqueue(json("""{"shops":[{"id":4,"name":"A"},{"id":9,"name":"B"}]}"""))
        server.enqueue(json("""{"today_orders":2,"new_orders":1,"needs_human":3}"""))
        server.enqueue(json("""{"role":"staff"}"""))
        val session = ShopSession(api, store)
        session.bootstrap()
        assertEquals(Phase.READY, session.phase)
        assertEquals(9, session.shopId)
        assertEquals("staff", session.role)
        assertEquals(false, session.canManage)
        assertEquals(3, session.needsHuman)
    }

    @Test fun rejectedKeyIsNotKept() = runTest {
        server.enqueue(json("""{"detail":"no"}""", 401))
        val session = ShopSession(api, store)
        session.signInWithKey("uap_live_wrong")
        assertEquals(Phase.SIGNED_OUT, session.phase)
        assertEquals(null, store.apiKey)
    }

    @Test fun badKeyPrefixIsRefusedLocally() = runTest {
        val session = ShopSession(api, store)
        session.signInWithKey("hello")
        assertTrue(session.error!!.contains("uap_live_"))
        assertEquals(0, server.requestCount)
    }

    @Test fun deleteAccountSignsOut() = runTest {
        store.apiKey = "k"
        store.selectedShopId = 1
        server.enqueue(json("""{"deleted":true}"""))
        val session = ShopSession(api, store)
        assertTrue(session.deleteAccount())
        assertEquals("DELETE", server.takeRequest().method)
        assertEquals(null, store.apiKey)
        assertEquals(null, store.selectedShopId)
    }
}
