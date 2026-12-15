//
//  NARNAApp.swift
//  NARNA
//
//  Created by NARNA Team on 11/10/2026.
//

import SwiftUI

@main
struct NARNAApp: App {
    @StateObject private var apiService = NARNAAPIService.shared

    init() {
        AppEdition.apply()
    }

    var body: some Scene {
        WindowGroup {
            if AppEdition.appStoreShopOnly {
                // App Store edition: the seller app only (see AppEdition).
                ShopRootView(asRoot: true)
            } else {
                ContentView()
                    .environmentObject(apiService)
                    .preferredColorScheme(.dark)
            }
        }
    }
}
