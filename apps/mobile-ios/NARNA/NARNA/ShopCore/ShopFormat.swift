//
//  ShopFormat.swift
//  ShopCore
//
//  Vietnamese-first formatting helpers (VND, relative time, status labels, price input).
//

import Foundation

enum ShopFormat {
    /// 149000 -> "149.000đ"
    static func vnd(_ amount: Int) -> String {
        let digits = String(abs(amount))
        var out = ""
        for (i, ch) in digits.reversed().enumerated() {
            if i > 0 && i % 3 == 0 { out.append(".") }
            out.append(ch)
        }
        return (amount < 0 ? "-" : "") + String(out.reversed()) + "đ"
    }

    static func vnd(_ amount: Int?) -> String { amount.map { vnd($0) } ?? "—" }

    static func vnd(_ amount: Double) -> String { vnd(Int(amount.rounded())) }

    /// 20 -> "$20"
    static func usd(_ amount: Double) -> String {
        amount == 0 ? "$0" : String(format: "$%.0f", amount)
    }

    /// Parses what an owner types into a price field: "149k", "149.000", "1,5tr", "149000đ".
    static func parsePrice(_ text: String) -> Int? {
        let t = text.lowercased().trimmingCharacters(in: .whitespacesAndNewlines)
        guard !t.isEmpty else { return nil }
        let numeric = t.filter { $0.isNumber || $0 == "," || $0 == "." }
        guard !numeric.isEmpty else { return nil }
        let isMillion = t.hasSuffix("tr") || t.hasSuffix("triệu") || t.hasSuffix("trieu")
        let isThousand = !isMillion && (t.hasSuffix("k") || t.hasSuffix("nghìn") || t.hasSuffix("nghin") || t.hasSuffix("ngàn"))
        if isMillion || isThousand {
            let n = Double(numeric.replacingOccurrences(of: ",", with: ".")) ?? Double(numeric.filter { $0.isNumber })
            guard let n else { return nil }
            return Int((n * (isMillion ? 1_000_000 : 1000)).rounded())
        }
        let digits = numeric.filter { $0.isNumber }
        return Int(digits)
    }

    static func orderStatusLabel(_ status: String) -> String {
        switch status {
        case "new": return "Mới"
        case "confirmed": return "Đã xác nhận"
        case "shipping": return "Đang giao"
        case "completed": return "Hoàn thành"
        case "canceled": return "Đã hủy"
        default: return status
        }
    }

    static let orderStatuses = ["new", "confirmed", "shipping", "completed", "canceled"]

    static func postStatusLabel(_ status: String) -> String {
        switch status {
        case "draft": return "Nháp"
        case "scheduled": return "Đã lên lịch"
        case "published": return "Đã đăng"
        case "failed": return "Lỗi"
        default: return status
        }
    }

    static func commentStatusLabel(_ status: String) -> String {
        switch status {
        case "replied": return "Đã trả lời + inbox"
        case "ignored": return "Bỏ qua"
        case "skipped_spam": return "Spam"
        case "skipped_quota": return "Hết hạn mức"
        case "needs_human": return "Cần người"
        case "skipped_gone": return "Bỏ qua - bình luận không còn tồn tại"
        case "error": return "Lỗi gửi"
        default: return status
        }
    }

    static func relativeTime(_ iso: String?, now: Date = Date()) -> String {
        guard let date = ShopDate.parse(iso) else { return "" }
        let s = Int(now.timeIntervalSince(date))
        if s < 60 { return "vừa xong" }
        if s < 3600 { return "\(s / 60) phút trước" }
        if s < 86_400 { return "\(s / 3600) giờ trước" }
        return "\(s / 86_400) ngày trước"
    }

    static func percent(_ value: Double) -> String {
        let r = (value * 10).rounded() / 10
        return r == r.rounded() ? "\(Int(r))%" : "\(r)%"
    }
}

enum ShopDate {
    /// Backend timestamps are ISO-8601 with microseconds and either `+00:00` or no zone (naive UTC).
    static func parse(_ iso: String?) -> Date? {
        guard var s = iso, !s.isEmpty else { return nil }
        var offset = 0
        if s.hasSuffix("Z") {
            s.removeLast()
        } else if let r = s.range(of: #"[+-]\d{2}:\d{2}$"#, options: .regularExpression) {
            let z = String(s[r])
            let sign = z.hasPrefix("-") ? -1 : 1
            let hh = Int(z.dropFirst().prefix(2)) ?? 0
            let mm = Int(z.suffix(2)) ?? 0
            offset = sign * (hh * 3600 + mm * 60)
            s.removeSubrange(r)
        }
        if let dot = s.firstIndex(of: ".") { s = String(s[..<dot]) }
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = TimeZone(secondsFromGMT: 0)
        f.dateFormat = "yyyy-MM-dd'T'HH:mm:ss"
        guard let base = f.date(from: s) else { return nil }
        return base.addingTimeInterval(TimeInterval(-offset))
    }

    static func iso(_ date: Date) -> String {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = TimeZone(secondsFromGMT: 0)
        f.dateFormat = "yyyy-MM-dd'T'HH:mm:ss'Z'"
        return f.string(from: date)
    }
}
