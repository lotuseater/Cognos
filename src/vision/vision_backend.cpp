#include "vision/vision_backend.h"

#include "common/source_identity.h"
#include "common/text_utils.h"

#include <algorithm>
#include <array>
#include <cctype>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <numeric>
#include <sstream>

namespace cognos {
namespace fs = std::filesystem;

namespace {

#if defined(_WIN32)
constexpr auto kPopen = _popen;
constexpr auto kPclose = _pclose;
#else
constexpr auto kPopen = popen;
constexpr auto kPclose = pclose;
#endif

std::string trim_copy(const std::string& text) {
    return trim(text);
}

std::string lowercase(std::string value) {
    std::transform(value.begin(), value.end(), value.begin(), [](unsigned char ch) {
        return static_cast<char>(std::tolower(ch));
    });
    return value;
}

double clamp_confidence(double value) {
    return std::max(0.01, std::min(0.99, value));
}

std::string shell_escape(const std::string& value) {
    std::string escaped;
    escaped.reserve(value.size() + 4);
#if defined(_WIN32)
    escaped.push_back('"');
    for (const char ch : value) {
        if (ch == '"') {
            escaped += "\"\"";
        } else {
            escaped.push_back(ch);
        }
    }
    escaped.push_back('"');
#else
    escaped.push_back('\'');
    for (const char ch : value) {
        if (ch == '\'') {
            escaped += "'\\''";
        } else {
            escaped.push_back(ch);
        }
    }
    escaped.push_back('\'');
#endif
    return escaped;
}

BoundingBox zone_bbox(const VisualZone& zone) {
    return {zone.x, zone.y, zone.width, zone.height};
}

int box_area(const BoundingBox& bbox) {
    return std::max(0, bbox.width) * std::max(0, bbox.height);
}

bool contains_point(const BoundingBox& bbox, int x, int y) {
    return x >= bbox.x && y >= bbox.y &&
           x < (bbox.x + bbox.width) &&
           y < (bbox.y + bbox.height);
}

std::string join_texts(const std::vector<std::string>& parts, const char* separator = "; ") {
    std::ostringstream out;
    for (std::size_t index = 0; index < parts.size(); ++index) {
        if (index > 0) {
            out << separator;
        }
        out << parts[index];
    }
    return out.str();
}

std::vector<std::string> significant_terms(const std::string& text) {
    std::vector<std::string> terms;
    std::istringstream iss(normalize_text(text));
    std::string token;
    while (iss >> token) {
        if (token.size() >= 3) {
            terms.push_back(token);
        }
    }
    return terms;
}

bool text_matches_query(const std::string& text, const std::vector<std::string>& query_terms) {
    if (query_terms.empty()) {
        return false;
    }
    const std::string normalized = normalize_text(text);
    return std::all_of(query_terms.begin(), query_terms.end(), [&](const std::string& term) {
        return normalized.find(term) != std::string::npos;
    });
}

GroundingResult ground_scene(const std::string& query,
                             VisualScene scene,
                             const std::string& backend_name) {
    GroundingResult result;
    result.backend = backend_name;
    result.scene = std::move(scene);

    const auto query_terms = significant_terms(query);
    std::vector<std::string> snippets;
    for (const auto& object : result.scene.objects) {
        const std::string haystack = object.label + " " +
                                     join_texts(std::vector<std::string>{
                                         object.attributes.contains("text") ? object.attributes.at("text") : std::string{},
                                         object.attributes.contains("role") ? object.attributes.at("role") : std::string{},
                                     }, " ");
        if (text_matches_query(haystack, query_terms)) {
            result.matched_object_ids.push_back(object.id);
            snippets.push_back(object.label);
        }
    }
    for (const auto& relation : result.scene.relations) {
        const std::string haystack = relation.subject_id + " " + relation.predicate + " " +
                                     relation.object_id + " " + relation.region_id;
        if (text_matches_query(haystack, query_terms)) {
            result.matched_relation_predicates.push_back(relation.predicate);
            snippets.push_back(relation.subject_id + " " + relation.predicate + " " +
                               (relation.object_id.empty() ? relation.region_id : relation.object_id));
        }
    }
    for (const auto& block : result.scene.text_blocks) {
        if (text_matches_query(block.text, query_terms)) {
            result.matched_texts.push_back(block.text);
            snippets.push_back(block.text);
        }
    }
    for (const auto& fact : result.scene.facts) {
        if (text_matches_query(fact.text + " " + fact.predicate, query_terms)) {
            snippets.push_back(fact.text);
        }
    }

    result.ok = !snippets.empty() || !result.scene.summary.empty();
    result.summary = snippets.empty() ? result.scene.summary : join_texts(snippets);
    if (!result.ok) {
        result.error_message = "no grounded visual match";
    }
    return result;
}

VisualObject object_from_zone(const VisualZone& zone) {
    VisualObject object;
    object.id = sanitize_atom(zone.label);
    object.bbox = zone_bbox(zone);
    object.confidence = clamp_confidence(0.58 + zone.edge_density * 0.35);

    const std::string normalized = lowercase(zone.label);
    if (normalized.find("button") != std::string::npos) {
        object.label = "button";
    } else if (normalized.find("document") != std::string::npos || normalized.find("text") != std::string::npos) {
        object.label = "document_region";
    } else {
        object.label = normalized;
    }

    object.attributes["zone_label"] = zone.label;
    if (normalized.find("save") != std::string::npos) {
        object.attributes["text"] = "Save";
        object.attributes["role"] = "primary_action";
    } else if (normalized.find("close") != std::string::npos) {
        object.attributes["text"] = "Close";
        object.attributes["role"] = "destructive_control";
    } else if (normalized.find("document") != std::string::npos) {
        object.attributes["role"] = "document_region";
    }
    return object;
}

std::vector<VisualAffordance> affordances_from_scene(const std::vector<VisualObject>& objects,
                                                     const std::vector<VisualFact>& facts) {
    std::vector<VisualAffordance> affordances;
    for (const auto& object : objects) {
        VisualAffordance affordance;
        affordance.target_id = object.id;
        affordance.confidence = object.confidence;
        if (object.label == "button") {
            affordance.clickable = true;
        }
        const auto role_it = object.attributes.find("role");
        if (role_it != object.attributes.end()) {
            affordance.primary_action = role_it->second == "primary_action";
            affordance.warning = role_it->second == "destructive_control";
        }
        affordances.push_back(affordance);
    }
    for (const auto& fact : facts) {
        if (fact.predicate == "visual_warning_present(alert_region)" && !affordances.empty()) {
            affordances.front().warning = true;
            affordances.front().confidence =
                std::max(affordances.front().confidence, clamp_confidence(fact.confidence));
        }
    }
    return affordances;
}

std::vector<VisualRelation> region_relations(const std::vector<VisualObject>& objects,
                                             const std::vector<VisualTextBlock>& blocks) {
    std::vector<VisualRelation> relations;
    for (const auto& object : objects) {
        for (const auto& block : blocks) {
            const int center_x = block.bbox.x + block.bbox.width / 2;
            const int center_y = block.bbox.y + block.bbox.height / 2;
            if (!contains_point(object.bbox, center_x, center_y)) {
                continue;
            }
            relations.push_back({object.id, "contains", block.id, {}, clamp_confidence(0.72)});
        }
    }
    return relations;
}

fs::path find_executable(const char* env_name, const std::string& fallback_name) {
    if (const char* override_path = std::getenv(env_name)) {
        if (*override_path != '\0') {
            return fs::path(override_path);
        }
    }
    if (const char* path_env = std::getenv("PATH")) {
        std::stringstream path_stream(path_env);
        std::string segment;
        while (std::getline(path_stream, segment, ':')) {
            if (segment.empty()) {
                continue;
            }
            const fs::path candidate = fs::path(segment) / fallback_name;
            if (fs::exists(candidate)) {
                return candidate;
            }
        }
    }
    return {};
}

} // namespace

NativeHeuristicVisionBackend::NativeHeuristicVisionBackend(ScreenAnalyzer* analyzer)
    : analyzer_(analyzer) {
    if (analyzer_ == nullptr) {
        owned_analyzer_ = std::make_unique<ScreenAnalyzer>();
        analyzer_ = owned_analyzer_.get();
    }
}

VisualScene NativeHeuristicVisionBackend::analyze(const ImageBuffer& image,
                                                  const VisionRequestOptions& options) const {
    analyzer_->analyze_screen(image);
    VisualScene scene;
    scene.backend = "native_heuristic";
    scene.source_path = options.source_path;
    scene.width = image.get_width();
    scene.height = image.get_height();
    scene.regions = analyzer_->get_zones();
    scene.facts = analyzer_->infer_facts();
    for (const auto& zone : scene.regions) {
        if (zone.label == "Background") {
            continue;
        }
        scene.objects.push_back(object_from_zone(zone));
    }
    scene.affordances = affordances_from_scene(scene.objects, scene.facts);
    std::vector<std::string> fact_texts;
    fact_texts.reserve(scene.facts.size());
    for (const auto& fact : scene.facts) {
        fact_texts.push_back(fact.text);
    }
    scene.summary = join_texts(fact_texts);
    if (!scene.facts.empty()) {
        double confidence_sum = 0.0;
        for (const auto& fact : scene.facts) {
            confidence_sum += fact.confidence;
        }
        scene.confidence = clamp_confidence(confidence_sum / static_cast<double>(scene.facts.size()));
    }
    return scene;
}

OCRResult NativeHeuristicVisionBackend::ocr(const ImageBuffer&,
                                            const std::vector<BoundingBox>&,
                                            const VisionRequestOptions&) const {
    OCRResult result;
    result.backend = "native_heuristic";
    result.error_message = "OCR is not provided by the native heuristic backend";
    return result;
}

GroundingResult NativeHeuristicVisionBackend::ground(const std::string& query,
                                                     const ImageBuffer& image,
                                                     const VisionRequestOptions& options) const {
    return ground_scene(query, analyze(image, options), "native_heuristic");
}

VisionBackendStatus NativeHeuristicVisionBackend::health() const {
    return {true, "native_heuristic", "ready", "native heuristic visual backend ready",
            {"regions", "facts", "objects", "affordances"}};
}

TesseractVisionBackend::TesseractVisionBackend(fs::path executable)
    : executable_(std::move(executable)) {
    if (executable_.empty()) {
        executable_ = find_executable("COGNOS_TESSERACT", "tesseract");
    }
}

fs::path TesseractVisionBackend::resolve_input_image_path(const ImageBuffer& image,
                                                          const VisionRequestOptions& options,
                                                          fs::path& temp_path,
                                                          std::string& error_message) const {
    if (!options.source_path.empty() && fs::exists(options.source_path)) {
        return options.source_path;
    }
    temp_path = fs::temp_directory_path() /
                ("cognos_visual_ocr_" + std::to_string(std::rand()) + ".ppm");
    if (!image.save_to_ppm(temp_path, &error_message)) {
        return {};
    }
    return temp_path;
}

VisualScene TesseractVisionBackend::analyze(const ImageBuffer& image,
                                            const VisionRequestOptions& options) const {
    VisualScene scene;
    scene.backend = "tesseract";
    scene.source_path = options.source_path;
    scene.width = image.get_width();
    scene.height = image.get_height();
    const OCRResult ocr_result = ocr(image, {}, options);
    scene.text_blocks = ocr_result.text_blocks;
    scene.ocr_coverage = ocr_result.coverage;
    scene.confidence = ocr_result.ok ? clamp_confidence(0.45 + ocr_result.coverage) : 0.0;
    if (!scene.text_blocks.empty()) {
        std::vector<std::string> text_parts;
        for (const auto& block : scene.text_blocks) {
            text_parts.push_back(block.text);
        }
        scene.summary = "OCR detected: " + join_texts(text_parts, " | ");
    }
    return scene;
}

OCRResult TesseractVisionBackend::ocr(const ImageBuffer& image,
                                      const std::vector<BoundingBox>&,
                                      const VisionRequestOptions& options) const {
    OCRResult result;
    result.backend = "tesseract";
    const VisionBackendStatus status = health();
    if (!status.ok) {
        result.error_message = status.detail;
        return result;
    }

    fs::path temp_path;
    std::string input_error;
    const fs::path input_path = resolve_input_image_path(image, options, temp_path, input_error);
    if (input_path.empty()) {
        result.error_message = input_error;
        return result;
    }

    const std::string language = options.language.empty() ? "eng" : options.language;
    const std::string command =
        shell_escape(executable_.string()) + " " + shell_escape(input_path.string()) +
        " stdout --psm 6 -l " + shell_escape(language) + " tsv 2>/dev/null";
    FILE* pipe = kPopen(command.c_str(), "r");
    if (pipe == nullptr) {
        result.error_message = "could not spawn tesseract";
        std::error_code cleanup_error;
        if (!temp_path.empty()) {
            fs::remove(temp_path, cleanup_error);
        }
        return result;
    }

    std::array<char, 4096> buffer{};
    std::string output;
    while (const std::size_t bytes = std::fread(buffer.data(), 1, buffer.size(), pipe)) {
        output.append(buffer.data(), bytes);
    }
    kPclose(pipe);

    std::error_code cleanup_error;
    if (!temp_path.empty()) {
        fs::remove(temp_path, cleanup_error);
    }

    std::istringstream lines(output);
    std::string line;
    bool header_skipped = false;
    int image_area = std::max(1, image.get_width() * image.get_height());
    int covered_area = 0;
    while (std::getline(lines, line)) {
        if (!header_skipped) {
            header_skipped = true;
            continue;
        }
        if (trim_copy(line).empty()) {
            continue;
        }
        std::vector<std::string> columns;
        std::stringstream row(line);
        std::string cell;
        while (std::getline(row, cell, '\t')) {
            columns.push_back(cell);
        }
        if (columns.size() < 12) {
            continue;
        }
        const std::string text = trim_copy(columns[11]);
        if (text.empty()) {
            continue;
        }
        const double confidence = std::max(0.0, std::stod(columns[10])) / 100.0;
        if (confidence <= 0.0) {
            continue;
        }
        VisualTextBlock block;
        block.id = "ocr_" + std::to_string(result.text_blocks.size());
        block.text = text;
        block.bbox = {std::stoi(columns[6]), std::stoi(columns[7]),
                      std::stoi(columns[8]), std::stoi(columns[9])};
        block.confidence = clamp_confidence(confidence);
        block.language = language;
        covered_area += box_area(block.bbox);
        result.text_blocks.push_back(std::move(block));
    }

    result.coverage = std::min(1.0, static_cast<double>(covered_area) / static_cast<double>(image_area));
    result.ok = !result.text_blocks.empty();
    if (!result.ok && result.error_message.empty()) {
        result.error_message = "tesseract returned no text blocks";
    }
    return result;
}

GroundingResult TesseractVisionBackend::ground(const std::string& query,
                                               const ImageBuffer& image,
                                               const VisionRequestOptions& options) const {
    return ground_scene(query, analyze(image, options), "tesseract");
}

VisionBackendStatus TesseractVisionBackend::health() const {
    if (executable_.empty()) {
        return {false, "tesseract", "missing_binary", "tesseract is not available on PATH", {"ocr"}};
    }
    return {true, "tesseract", "ready", "tesseract OCR backend ready", {"ocr", "text_blocks"}};
}

VisualScene SceneAssembler::fuse(const VisualScene& base_scene,
                                 const OCRResult& ocr_result) {
    VisualScene scene = base_scene;
    scene.backend = ocr_result.ok ? base_scene.backend + "+ocr" : base_scene.backend;
    if (ocr_result.ok) {
        scene.text_blocks = ocr_result.text_blocks;
        scene.ocr_coverage = ocr_result.coverage;
        const auto additional_relations = region_relations(scene.objects, scene.text_blocks);
        scene.relations.insert(scene.relations.end(), additional_relations.begin(), additional_relations.end());

        for (auto& object : scene.objects) {
            for (const auto& block : scene.text_blocks) {
                const int center_x = block.bbox.x + block.bbox.width / 2;
                const int center_y = block.bbox.y + block.bbox.height / 2;
                if (contains_point(object.bbox, center_x, center_y) &&
                    !block.text.empty() &&
                    object.attributes.find("text") == object.attributes.end()) {
                    object.attributes["text"] = block.text;
                }
            }
        }
    }

    std::vector<std::string> summary_parts;
    for (const auto& fact : scene.facts) {
        summary_parts.push_back(fact.text);
    }
    if (!scene.text_blocks.empty()) {
        std::vector<std::string> ocr_texts;
        for (const auto& block : scene.text_blocks) {
            ocr_texts.push_back(block.text);
            if (ocr_texts.size() >= 4) {
                break;
            }
        }
        summary_parts.push_back("Visible text: " + join_texts(ocr_texts, ", "));
    }
    scene.summary = join_texts(summary_parts);
    scene.confidence = clamp_confidence(std::max(scene.confidence, 0.45 + scene.ocr_coverage * 0.25));
    return scene;
}

VisionBackendRegistry::VisionBackendRegistry(const StorageLayout& layout,
                                             ScreenAnalyzer* analyzer)
    : layout_(layout),
      native_backend_(std::make_shared<NativeHeuristicVisionBackend>(analyzer)),
      ocr_backend_(std::make_shared<TesseractVisionBackend>()) {}

VisualScene VisionBackendRegistry::analyze(const ImageBuffer& image,
                                           const VisionRequestOptions& options,
                                           VisionBackendSelectionPolicy policy) const {
    VisualScene native_scene = native_backend_->analyze(image, options);
    if (policy == VisionBackendSelectionPolicy::NativeOnly || !ocr_available() || !options.prefer_ocr) {
        return native_scene;
    }
    const OCRResult ocr_result = ocr_backend_->ocr(image, {}, options);
    if (policy == VisionBackendSelectionPolicy::OcrEnhanced || policy == VisionBackendSelectionPolicy::Fused) {
        return SceneAssembler::fuse(native_scene, ocr_result);
    }
    return native_scene;
}

GroundingResult VisionBackendRegistry::ground(const std::string& query,
                                              const ImageBuffer& image,
                                              const VisionRequestOptions& options,
                                              VisionBackendSelectionPolicy policy) const {
    const VisualScene scene = analyze(image, options, policy);
    return ground_scene(query, scene, scene.backend);
}

std::vector<VisionBackendStatus> VisionBackendRegistry::health_report() const {
    return {native_backend_->health(), ocr_backend_->health()};
}

bool VisionBackendRegistry::ocr_available() const {
    return ocr_backend_->health().ok;
}

} // namespace cognos
