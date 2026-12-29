package org.narna.mobile

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.narna.mobile.data.Catalog
import org.narna.mobile.data.Format
import org.narna.mobile.data.ModuleRender
import org.narna.mobile.data.Tab
import org.narna.mobile.ui.mergeKnowledge

class CatalogTest {
    @Test fun pageIdsAreUnique() {
        val ids = Catalog.pages.map { it.id }
        assertEquals(ids.size, ids.toSet().size)
    }

    @Test fun everyVisiblePageAppearsOnceAcrossTabs() {
        for (role in listOf("owner", "manager", "staff")) {
            val inTabs = Tab.entries.flatMap { t -> Catalog.sections(role, t).flatMap { it.second } }.map { it.id }
            assertEquals(role, Catalog.visible(role).map { it.id }.sorted(), inTabs.sorted())
        }
    }

    @Test fun staffSeesOnlyFrontlinePages() {
        val staff = Catalog.visible("staff").map { it.id }.toSet()
        assertEquals(setOf("inbox", "comments", "inventory", "customers", "fulfillment"), staff)
        assertFalse("approvals" in staff)
        assertTrue(Catalog.sections("staff", Tab.WORK).isEmpty())
    }

    @Test fun managerHasNoSecurityPage() {
        assertFalse(Catalog.visible("manager").any { it.id == "security" })
        assertTrue(Catalog.visible("owner").any { it.id == "security" })
    }

    @Test fun skipRemovesPages() {
        val sales = Catalog.sections("owner", Tab.SALES, skip = setOf("inbox", "business")).flatMap { it.second }.map { it.id }
        assertFalse("inbox" in sales)
        assertFalse("business" in sales)
        assertTrue("products" in sales)
    }

    @Test fun moduleRenderListsRowsWithStatus() {
        val payload = Json.parseToJsonElement("""{"approvals":[{"id":7,"title":"Đăng bài Noel","status":"pending"}]}""")
        val sections = ModuleRender.sections("notifications", payload)
        val row = sections.first().rows.first()
        assertEquals("7", row.id)
        assertEquals("Đăng bài Noel", row.title)
        assertTrue(row.badge.isNotBlank())
    }

    @Test fun moduleRenderPolicyShowsMissing() {
        val payload = Json.parseToJsonElement("""{"knowledge":{"opening_hours":"8h-21h"}}""")
        val rows = ModuleRender.sections("policies", payload).first().rows
        assertEquals("8h-21h", rows.first { it.id == "opening_hours" }.detail)
        assertEquals("Chưa điền", rows.first { it.id == "return_policy" }.detail)
    }

    @Test fun moduleRenderEmptyPayloadHasPlaceholder() {
        val sections = ModuleRender.sections("projects", JsonObject(emptyMap()))
        assertEquals(1, sections.size)
        assertTrue(sections.first().rows.isEmpty())
    }

    @Test fun vndFormatting() {
        assertEquals("1.250.000 ₫", Format.vnd(1_250_000))
        assertEquals("0 ₫", Format.vnd(0))
        assertEquals("Đang giao", Format.orderStatus("shipping"))
    }

    @Test fun knowledgeMergeKeepsOtherKeys() {
        val raw = JsonObject(mapOf("products" to Json.parseToJsonElement("[1,2]"), "opening_hours" to JsonPrimitive("old")))
        val merged = mergeKnowledge(raw, mapOf("opening_hours" to " 9h-22h "))
        assertEquals(JsonPrimitive("9h-22h"), merged["opening_hours"])
        assertEquals(raw["products"], merged["products"])
    }
}
