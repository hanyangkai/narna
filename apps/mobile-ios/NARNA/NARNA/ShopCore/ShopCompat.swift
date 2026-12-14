//
//  ShopCompat.swift
//  ShopCore
//
//  Combine is unavailable on Linux (where the ShopCore unit tests also run), so provide the two
//  names the view models need. On Apple platforms the real Combine types are used.
//

import Foundation

#if canImport(FoundationNetworking)
@_exported import FoundationNetworking
#endif

#if !canImport(Combine)
public protocol ObservableObject: AnyObject {}

@propertyWrapper
public struct Published<Value> {
    public var wrappedValue: Value
    public init(wrappedValue: Value) { self.wrappedValue = wrappedValue }
}
#endif
