//
//  ShopErrors.swift
//  ShopCore
//

import Foundation

enum ShopAPIError: Error, Equatable {
    case notSignedIn
    case invalidURL
    case unauthorized
    case server(status: Int, message: String, code: String?)
    case decoding(String)
    case transport(String)

    /// Vietnamese, owner-facing message.
    var userMessage: String {
        switch self {
        case .notSignedIn: return "Bạn chưa đăng nhập Nana Shop."
        case .invalidURL: return "Địa chỉ máy chủ không hợp lệ."
        case .unauthorized: return "API key không hợp lệ hoặc đã bị thu hồi. Vui lòng đăng nhập lại."
        case .server(let status, let message, let code):
            if status == 402 || code == "plan_required" || code == "plan_limit" {
                return message.isEmpty ? "Tính năng này cần nâng cấp gói." : message
            }
            if status == 429 { return "Hệ thống đang bận, vui lòng thử lại sau ít giây." }
            if status >= 500 { return "Máy chủ gặp sự cố (\(status)). \(message)" }
            return message.isEmpty ? "Yêu cầu thất bại (\(status))." : message
        case .decoding: return "Dữ liệu từ máy chủ không đúng định dạng. Hãy cập nhật ứng dụng."
        case .transport: return "Không kết nối được máy chủ. Kiểm tra mạng và thử lại."
        }
    }

    var isAuthFailure: Bool { self == .unauthorized || self == .notSignedIn }
}

func shopMessage(for error: Error) -> String {
    if let e = error as? ShopAPIError { return e.userMessage }
    return ShopAPIError.transport(error.localizedDescription).userMessage
}
