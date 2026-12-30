import XCTest
@testable import ShopCore

final class FormatTests: XCTestCase {
    func testVND() {
        XCTAssertEqual(ShopFormat.vnd(149000), "149.000đ")
        XCTAssertEqual(ShopFormat.vnd(0), "0đ")
        XCTAssertEqual(ShopFormat.vnd(1_250_000), "1.250.000đ")
        XCTAssertEqual(ShopFormat.vnd(999), "999đ")
        XCTAssertEqual(ShopFormat.vnd(nil as Int?), "—")
        XCTAssertEqual(ShopFormat.vnd(299000.4), "299.000đ")
    }

    func testParsePrice() {
        XCTAssertEqual(ShopFormat.parsePrice("149k"), 149000)
        XCTAssertEqual(ShopFormat.parsePrice(" 149.000đ "), 149000)
        XCTAssertEqual(ShopFormat.parsePrice("1.250.000"), 1_250_000)
        XCTAssertEqual(ShopFormat.parsePrice("1,5tr"), 1_500_000)
        XCTAssertEqual(ShopFormat.parsePrice("28K"), 28000)
        XCTAssertEqual(ShopFormat.parsePrice("135000"), 135000)
        XCTAssertNil(ShopFormat.parsePrice(""))
        XCTAssertNil(ShopFormat.parsePrice("abc"))
    }

    func testDateParsingHandlesNaiveOffsetAndZulu() throws {
        let naive = try XCTUnwrap(ShopDate.parse("2026-12-13T16:53:20.471234"))
        let zulu = try XCTUnwrap(ShopDate.parse("2026-12-13T16:53:20Z"))
        let plus0 = try XCTUnwrap(ShopDate.parse("2026-12-13T16:53:20.1+00:00"))
        let plus7 = try XCTUnwrap(ShopDate.parse("2026-12-13T23:53:20+07:00"))
        XCTAssertEqual(naive, zulu)
        XCTAssertEqual(zulu, plus0)
        XCTAssertEqual(zulu, plus7)
        XCTAssertNil(ShopDate.parse(nil))
        XCTAssertNil(ShopDate.parse("not a date"))
        XCTAssertEqual(ShopDate.iso(zulu), "2026-12-13T16:53:20Z")
    }

    func testRelativeTime() {
        let now = ShopDate.parse("2026-12-14T00:00:00Z")!
        XCTAssertEqual(ShopFormat.relativeTime("2026-12-13T23:59:50Z", now: now), "vừa xong")
        XCTAssertEqual(ShopFormat.relativeTime("2026-12-13T23:45:00Z", now: now), "15 phút trước")
        XCTAssertEqual(ShopFormat.relativeTime("2026-12-13T21:00:00Z", now: now), "3 giờ trước")
        XCTAssertEqual(ShopFormat.relativeTime("2026-12-11T00:00:00Z", now: now), "3 ngày trước")
        XCTAssertEqual(ShopFormat.relativeTime(nil, now: now), "")
    }

    func testLabels() {
        XCTAssertEqual(ShopFormat.orderStatuses.map(ShopFormat.orderStatusLabel), ["Mới", "Đã xác nhận", "Đang giao", "Hoàn thành", "Đã hủy"])
        XCTAssertEqual(ShopFormat.postStatusLabel("scheduled"), "Đã lên lịch")
        XCTAssertEqual(ShopFormat.commentStatusLabel("skipped_spam"), "Spam")
        XCTAssertEqual(ShopFormat.commentStatusLabel("skipped_gone"), "Bỏ qua - bình luận không còn tồn tại")
        XCTAssertEqual(ShopFormat.percent(80), "80%")
        XCTAssertEqual(ShopFormat.percent(0.13), "0.1%")
    }

    func testJSONValueRoundTripKeepsIntsAsInts() throws {
        let src = #"{"a":149000,"b":1.5,"c":[true,null,"x"],"d":{"e":"f"}}"#
        let v = try JSONDecoder().decode(JSONValue.self, from: Data(src.utf8))
        XCTAssertEqual(v["a"], .int(149000))
        XCTAssertEqual(v["b"], .double(1.5))
        let out = String(data: try JSONEncoder().encode(v["a"]!), encoding: .utf8)
        XCTAssertEqual(out, "149000")
        XCTAssertEqual(v["d"]?["e"]?.stringValue, "f")
    }
}
