import CoreVideo
import Foundation

// Offline integration source. The host cannot access a capture device here.
@main enum CameraHost {
    static func main() async {
        let dual = CommandLine.arguments.contains("--dual")
        let feeds = dual ? [CameraFeed(), CameraFeed(scanner: true)] : [CameraFeed()]
        let done = DispatchSemaphore(value: 0)
        let valid = DispatchSemaphore(value: 0)
        var sessions = [String]()
        for (index, feed) in feeds.enumerated() {
            let session = await feed.listen(connected: { valid.signal() }, ended: { done.signal() }) {
                // Padded 16:9 input. The 4:3 crop removes the green side borders,
                // leaving a yellow marker in the upper left, red above and blue below.
                var image: CVPixelBuffer?
                let attributes = [kCVPixelBufferBytesPerRowAlignmentKey: 256] as CFDictionary
                guard CVPixelBufferCreate(nil, 160, 90, kCVPixelFormatType_32BGRA, attributes, &image) == 0,
                      let image, CVPixelBufferLockBaseAddress(image, []) == 0 else { exit(4) }
                let pitch = CVPixelBufferGetBytesPerRow(image) / 4
                let p = CVPixelBufferGetBaseAddress(image)!.assumingMemoryBound(to: UInt32.self)
                for y in 0..<90 {
                    for x in 0..<160 {
                        if index == 1 || x < 20 || x >= 140 { p[y*pitch+x] = 0xff00ff00 }
                        else if y < 20 && x < 40 { p[y*pitch+x] = 0xffffff00 }
                        else { p[y*pitch+x] = y < 45 ? 0xffff0000 : 0xff0000ff }
                    }
                }
                CVPixelBufferUnlockBaseAddress(image, [])
                feed.consume(image)
            }
            guard let session else { exit(2) }
            sessions.append(session)
        }
        let session = sessions.joined(separator: ",")
        FileHandle.standardOutput.write(Data((session + "\n").utf8))
        withExtendedLifetime(feeds) {
            for _ in feeds { waitForOutput(valid, done) }
        }
    }

    static func waitForOutput(_ valid: DispatchSemaphore, _ done: DispatchSemaphore) {
        guard valid.wait(timeout: .now() + 40) == .success,
              done.wait(timeout: .now() + 15) == .success else { exit(3) }
    }
}
