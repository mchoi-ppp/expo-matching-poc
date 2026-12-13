import Foundation
import ImageIO
import Vision

struct Line: Encodable {
    let text: String
    let x: Double
    let y: Double
    let width: Double
    let height: Double
    let confidence: Float
    let upright: Bool
}

struct Reading: Encodable {
    let rotation: Int
    let score: Double
    let lines: [Line]
}

struct Scan: Encodable {
    let filename: String
    let readings: [Reading]
}

func recognize(_ image: CGImage, rotation: Int, orientation: CGImagePropertyOrientation) throws -> Reading {
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.recognitionLanguages = ["ko-KR", "en-US", "zh-Hans"]
    try VNImageRequestHandler(cgImage: image, orientation: orientation).perform([request])
    let lines = (request.results ?? []).compactMap { observation -> Line? in
        guard let candidate = observation.topCandidates(1).first else { return nil }
        let box = observation.boundingBox
        let range = candidate.string.startIndex..<candidate.string.endIndex
        let quad = try? candidate.boundingBox(for: range)
        let upright = quad.map { q in
            q.topRight.x > q.topLeft.x && q.topLeft.y > q.bottomLeft.y &&
                abs(q.topRight.y - q.topLeft.y) < (q.topRight.x - q.topLeft.x) * 0.6
        } ?? false
        return Line(text: candidate.string, x: box.minX, y: 1 - box.maxY, width: box.width,
                    height: box.height, confidence: candidate.confidence, upright: upright)
    }
    let score = lines.reduce(0.0) { sum, line in
        let length = line.text.unicodeScalars.filter { CharacterSet.letters.contains($0) }.count
        let orientationWeight = line.upright ? 1.0 : 0.03
        return sum + Double(length) * pow(Double(line.confidence), 2) * orientationWeight
    }
    return Reading(rotation: rotation, score: score, lines: lines)
}

let folder = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
let files = try FileManager.default.contentsOfDirectory(at: folder, includingPropertiesForKeys: nil)
    .filter { ["jpg", "jpeg", "png"].contains($0.pathExtension.lowercased()) }
    .sorted { $0.lastPathComponent < $1.lastPathComponent }
let orientations: [(Int, CGImagePropertyOrientation)] = [(0, .up), (90, .left), (180, .down), (270, .right)]
let options = [kCGImageSourceCreateThumbnailFromImageAlways: true, kCGImageSourceThumbnailMaxPixelSize: 1250] as CFDictionary
let queue = OperationQueue()
queue.maxConcurrentOperationCount = 3
let outputLock = NSLock()
for url in files {
    queue.addOperation {
        guard let source = CGImageSourceCreateWithURL(url as CFURL, nil),
              let image = CGImageSourceCreateThumbnailAtIndex(source, 0, options) else { return }
        var readings: [Reading] = []
        for (rotation, orientation) in orientations {
            if let reading = try? recognize(image, rotation: rotation, orientation: orientation) {
                readings.append(reading)
            }
        }
        readings.sort { a, b in a.score == b.score ? a.rotation < b.rotation : a.score > b.score }
        let scan = Scan(filename: url.lastPathComponent, readings: Array(readings.prefix(2)))
        guard let json = try? JSONEncoder().encode(scan) else { return }
        outputLock.lock()
        FileHandle.standardOutput.write(json)
        FileHandle.standardOutput.write(Data([10]))
        outputLock.unlock()
    }
}
queue.waitUntilAllOperationsAreFinished()
