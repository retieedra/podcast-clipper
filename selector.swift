import Foundation
import FoundationModels

struct Input: Decodable { let transcript: String; let ranges: [String] }

@main struct Editor {
    static func main() async {
        do {
            let prompt = try String(contentsOfFile: CommandLine.arguments[1], encoding: .utf8)
            let input = try JSONDecoder().decode(Input.self, from: FileHandle.standardInput.readDataToEndOfFile())
            guard SystemLanguageModel.default.availability == .available else {
                throw NSError(domain: "Moment", code: 1, userInfo: [NSLocalizedDescriptionKey:"On-device model unavailable. Check Apple Intelligence settings."])
            }
            let session = LanguageModelSession(instructions: prompt)
            let cut = DynamicGenerationSchema(name: "Cut", properties: [
                .init(name:"range", description:"Start and end IDs of the strongest complete exchange, inclusive", schema:.init(name:"RangeID", anyOf:input.ranges)),
                .init(name:"title", schema:.init(type:String.self)), .init(name:"payoff", schema:.init(type:String.self))])
            let root = DynamicGenerationSchema(name:"Selection", properties:[.init(name:"clips", schema:.init(arrayOf:cut, maximumElements:3))])
            let schema = try GenerationSchema(root:root, dependencies:[])
            let result = try await session.respond(to: input.transcript, schema: schema, options: GenerationOptions(sampling: .greedy))
            print(result.content.jsonString)
        } catch {
            FileHandle.standardError.write(Data(error.localizedDescription.utf8))
            exit(1)
        }
    }
}
