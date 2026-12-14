import Foundation
import XCTest
@testable import ShopCore

enum Fixture {
    static func data(_ name: String, file: StaticString = #filePath) -> Data {
        let url = URL(fileURLWithPath: "\(file)").deletingLastPathComponent()
            .appendingPathComponent("Fixtures/\(name).json")
        guard let d = try? Data(contentsOf: url) else { fatalError("missing fixture \(name)") }
        return d
    }

    static func decode<T: Decodable>(_ type: T.Type, _ name: String) throws -> T {
        try JSONDecoder().decode(T.self, from: data(name))
    }
}

/// Scripted transport: routes by "METHOD path" and records every request.
final class MockTransport: ShopTransport {
    struct Recorded { let method: String; let path: String; let query: String?; let body: Data?; let auth: String? }

    var routes: [String: (Int, Data)] = [:]
    var failure: Error?
    private(set) var recorded: [Recorded] = []

    func route(_ method: String, _ path: String, status: Int = 200, fixture: String) {
        routes["\(method) \(path)"] = (status, Fixture.data(fixture))
    }

    func route(_ method: String, _ path: String, status: Int = 200, json: String) {
        routes["\(method) \(path)"] = (status, Data(json.utf8))
    }

    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        let url = request.url!
        let method = request.httpMethod ?? "GET"
        recorded.append(Recorded(method: method, path: url.path, query: url.query, body: request.httpBody,
                                 auth: request.value(forHTTPHeaderField: "Authorization")))
        if let failure { throw failure }
        guard let (status, data) = routes["\(method) \(url.path)"] else {
            return (Data("{\"detail\":\"no route\"}".utf8), HTTPURLResponse(url: url, statusCode: 404, httpVersion: nil, headerFields: nil)!)
        }
        return (data, HTTPURLResponse(url: url, statusCode: status, httpVersion: nil, headerFields: nil)!)
    }

    func requests(_ method: String, _ path: String) -> [Recorded] { recorded.filter { $0.method == method && $0.path == path } }
    func bodyJSON(_ r: Recorded) -> [String: Any] {
        (r.body.flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any]) ?? [:]
    }
}

@MainActor
struct Harness {
    let transport = MockTransport()
    let credentials: InMemoryShopCredentialStore
    let client: ShopAPIClient

    init(signedIn: Bool = true) {
        credentials = InMemoryShopCredentialStore(apiKey: signedIn ? "uap_live_testkey" : nil)
        client = ShopAPIClient(baseURL: "https://api.test", transport: transport, credentials: credentials)
    }

    func session() -> ShopSession { ShopSession(client: client, credentials: credentials) }
}

let shopPrefix = "/v1/shop/shops/1"
