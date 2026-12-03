import Foundation

/// PerX per iPad implementation of DevicePushAPI, wrapping HubAPIClient.
@MainActor
final class IPadPushAPI: DevicePushAPI {
    private let hub: HubAPIClient

    init(hub: HubAPIClient) {
        self.hub = hub
    }

    private struct RegisterBody: Encodable {
        let token: String
        let token_type: String
        let platform: String
        let bundle_id: String?
        let environment: String
        let app: String
    }
    private struct RegisterResponse: Decodable { let id: String }
    private struct EmptyBody: Encodable {}
    private struct LiveKitTokenResponseDTO: Decodable {
        let token: String
        let livekit_url: String
        let room_name: String
        let is_pstn: Bool?
    }
    private struct ActionBody: Encodable {
        let action_type: String
        let device_id: String? = CommunicationDeviceIdentity.current
    }
    private struct ActionResponse: Decodable {
        let session_id: String?
        let livekit_token: LiveKitTokenResponseDTO?
    }

    func registerDeviceToken(
        token: String, tokenType: String, platform: String,
        bundleId: String?, environment: String, app: String
    ) async throws {
        let body = RegisterBody(
            token: token, token_type: tokenType, platform: platform,
            bundle_id: bundleId, environment: environment, app: app
        )
        let _: RegisterResponse = try await hub.cloudPost(
            endpoint: "/api/v1/devices/register", body: body
        )
    }

    func unregisterDeviceToken(token: String) async throws {
        try await hub.cloudDelete(endpoint: "/api/v1/devices/\(token)")
    }

    func mintLiveKitToken(sessionId: String) async throws -> PushLiveKitToken? {
        let resp: LiveKitTokenResponseDTO = try await hub.cloudPost(
            endpoint: "/api/v1/communications/sessions/\(sessionId)/livekit-token",
            body: EmptyBody()
        )
        return PushLiveKitToken(token: resp.token, url: resp.livekit_url, roomName: resp.room_name, isPSTN: resp.is_pstn ?? false)
    }

    func answerIncomingCall(sessionId: String) async throws -> PushLiveKitToken? {
        let response: ActionResponse = try await hub.cloudPost(
            endpoint: "/api/v1/communications/sessions/\(sessionId)/actions",
            body: ActionBody(action_type: "answer")
        )
        return response.livekit_token.map {
            PushLiveKitToken(token: $0.token, url: $0.livekit_url, roomName: $0.room_name, isPSTN: $0.is_pstn ?? false)
        }
    }

    func acknowledgeSessionAction(sessionId: String, actionType: String) async throws {
        let _: ActionResponse = try await hub.cloudPost(
            endpoint: "/api/v1/communications/sessions/\(sessionId)/actions",
            body: ActionBody(action_type: actionType)
        )
    }
}
