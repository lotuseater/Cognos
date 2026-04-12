#include "vision/perception_replay.h"

#include <fstream>
#include <regex>
#include <sstream>

namespace cognos {
namespace {

std::string json_escape(const std::string& text) {
    std::string escaped;
    escaped.reserve(text.size() + 8);
    for (const char ch : text) {
        switch (ch) {
            case '\\': escaped += "\\\\"; break;
            case '"': escaped += "\\\""; break;
            case '\n': escaped += "\\n"; break;
            case '\r': escaped += "\\r"; break;
            case '\t': escaped += "\\t"; break;
            default: escaped.push_back(ch); break;
        }
    }
    return escaped;
}

std::string json_unescape(std::string text) {
    std::string out;
    out.reserve(text.size());
    bool escaping = false;
    for (const char ch : text) {
        if (escaping) {
            switch (ch) {
                case 'n': out.push_back('\n'); break;
                case 'r': out.push_back('\r'); break;
                case 't': out.push_back('\t'); break;
                default: out.push_back(ch); break;
            }
            escaping = false;
        } else if (ch == '\\') {
            escaping = true;
        } else {
            out.push_back(ch);
        }
    }
    return out;
}

std::string array_to_json(const std::vector<std::string>& values) {
    std::ostringstream out;
    out << "[";
    for (std::size_t index = 0; index < values.size(); ++index) {
        if (index > 0) {
            out << ",";
        }
        out << "\"" << json_escape(values[index]) << "\"";
    }
    out << "]";
    return out.str();
}

std::string extract_json_string_field(const std::string& line, const std::string& key) {
    const std::regex pattern("\"" + key + "\"\\s*:\\s*\"([^\"]*)\"");
    std::smatch match;
    if (std::regex_search(line, match, pattern) && match.size() >= 2) {
        return json_unescape(match[1].str());
    }
    return {};
}

std::vector<std::string> extract_json_array_field(const std::string& line, const std::string& key) {
    const std::regex pattern("\"" + key + "\"\\s*:\\s*\\[(.*?)\\]");
    std::smatch match;
    if (!std::regex_search(line, match, pattern) || match.size() < 2) {
        return {};
    }

    std::vector<std::string> values;
    const std::regex item_pattern("\"([^\"]*)\"");
    const std::string body = match[1].str();
    for (auto it = std::sregex_iterator(body.begin(), body.end(), item_pattern);
         it != std::sregex_iterator();
         ++it) {
        values.push_back(json_unescape((*it)[1].str()));
    }
    return values;
}

} // namespace

PerceptionReplayStore::PerceptionReplayStore(StorageLayout layout)
    : layout_(std::move(layout)) {}

std::filesystem::path PerceptionReplayStore::cases_path() const {
    return layout_.visual_replay_dir() / "cases.jsonl";
}

bool PerceptionReplayStore::append_case(const PerceptionReplayCase& replay_case) const {
    layout_.ensure_directories();
    std::ofstream out(cases_path(), std::ios::binary | std::ios::app);
    if (!out.is_open()) {
        return false;
    }
    out << "{"
        << "\"case_id\":\"" << json_escape(replay_case.case_id) << "\","
        << "\"image_path\":\"" << json_escape(replay_case.image_path.string()) << "\","
        << "\"expected_predicates\":" << array_to_json(replay_case.expected_predicates) << ","
        << "\"expected_text_fragments\":" << array_to_json(replay_case.expected_text_fragments) << ","
        << "\"expected_relations\":" << array_to_json(replay_case.expected_relations) << ","
        << "\"answer_constraints\":" << array_to_json(replay_case.answer_constraints) << ","
        << "\"notes\":\"" << json_escape(replay_case.notes) << "\""
        << "}\n";
    return out.good();
}

std::vector<PerceptionReplayCase> PerceptionReplayStore::load_cases() const {
    std::vector<PerceptionReplayCase> cases;
    std::ifstream in(cases_path());
    if (!in.is_open()) {
        return cases;
    }

    std::string line;
    while (std::getline(in, line)) {
        if (line.empty()) {
            continue;
        }
        PerceptionReplayCase replay_case;
        replay_case.case_id = extract_json_string_field(line, "case_id");
        replay_case.image_path = extract_json_string_field(line, "image_path");
        replay_case.expected_predicates = extract_json_array_field(line, "expected_predicates");
        replay_case.expected_text_fragments = extract_json_array_field(line, "expected_text_fragments");
        replay_case.expected_relations = extract_json_array_field(line, "expected_relations");
        replay_case.answer_constraints = extract_json_array_field(line, "answer_constraints");
        replay_case.notes = extract_json_string_field(line, "notes");
        if (!replay_case.case_id.empty()) {
            cases.push_back(std::move(replay_case));
        }
    }
    return cases;
}

} // namespace cognos
