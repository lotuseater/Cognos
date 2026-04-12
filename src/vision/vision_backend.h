#pragma once

#include "common/storage_paths.h"
#include "vision/visual_processor.h"

#include <filesystem>
#include <memory>
#include <optional>
#include <string>
#include <unordered_map>
#include <vector>

namespace cognos {

struct BoundingBox {
    int x = 0;
    int y = 0;
    int width = 0;
    int height = 0;
};

struct VisualObject {
    std::string id;
    std::string label;
    BoundingBox bbox;
    double confidence = 0.0;
    std::unordered_map<std::string, std::string> attributes;
};

struct VisualTextBlock {
    std::string id;
    std::string text;
    BoundingBox bbox;
    double confidence = 0.0;
    std::string language;
};

struct VisualRelation {
    std::string subject_id;
    std::string predicate;
    std::string object_id;
    std::string region_id;
    double confidence = 0.0;
};

struct VisualAffordance {
    std::string target_id;
    bool clickable = false;
    bool editable = false;
    bool warning = false;
    bool primary_action = false;
    bool disabled = false;
    bool selected = false;
    double confidence = 0.0;
};

struct VisualScene {
    std::string backend;
    std::filesystem::path source_path;
    int width = 0;
    int height = 0;
    std::vector<VisualZone> regions;
    std::vector<VisualObject> objects;
    std::vector<VisualTextBlock> text_blocks;
    std::vector<VisualRelation> relations;
    std::vector<VisualAffordance> affordances;
    std::vector<VisualFact> facts;
    std::string summary;
    double confidence = 0.0;
    double ocr_coverage = 0.0;
};

struct OCRResult {
    bool ok = false;
    std::string backend;
    std::vector<VisualTextBlock> text_blocks;
    double coverage = 0.0;
    std::string error_message;
};

struct GroundingResult {
    bool ok = false;
    std::string backend;
    VisualScene scene;
    std::vector<std::string> matched_object_ids;
    std::vector<std::string> matched_relation_predicates;
    std::vector<std::string> matched_texts;
    std::string summary;
    std::string error_message;
};

struct VisionBackendStatus {
    bool ok = false;
    std::string backend;
    std::string status;
    std::string detail;
    std::vector<std::string> capabilities;
};

struct VisionRequestOptions {
    std::filesystem::path source_path;
    std::string language = "eng";
    bool prefer_ocr = true;
};

class VisionBackend {
public:
    virtual ~VisionBackend() = default;

    [[nodiscard]] virtual VisualScene analyze(const ImageBuffer& image,
                                              const VisionRequestOptions& options = {}) const = 0;
    [[nodiscard]] virtual OCRResult ocr(const ImageBuffer& image,
                                        const std::vector<BoundingBox>& regions = {},
                                        const VisionRequestOptions& options = {}) const = 0;
    [[nodiscard]] virtual GroundingResult ground(const std::string& query,
                                                 const ImageBuffer& image,
                                                 const VisionRequestOptions& options = {}) const = 0;
    [[nodiscard]] virtual VisionBackendStatus health() const = 0;
};

class NativeHeuristicVisionBackend final : public VisionBackend {
public:
    explicit NativeHeuristicVisionBackend(ScreenAnalyzer* analyzer = nullptr);

    [[nodiscard]] VisualScene analyze(const ImageBuffer& image,
                                      const VisionRequestOptions& options = {}) const override;
    [[nodiscard]] OCRResult ocr(const ImageBuffer& image,
                                const std::vector<BoundingBox>& regions = {},
                                const VisionRequestOptions& options = {}) const override;
    [[nodiscard]] GroundingResult ground(const std::string& query,
                                         const ImageBuffer& image,
                                         const VisionRequestOptions& options = {}) const override;
    [[nodiscard]] VisionBackendStatus health() const override;

private:
    std::unique_ptr<ScreenAnalyzer> owned_analyzer_;
    ScreenAnalyzer* analyzer_ = nullptr;
};

class TesseractVisionBackend final : public VisionBackend {
public:
    explicit TesseractVisionBackend(std::filesystem::path executable = {});

    [[nodiscard]] VisualScene analyze(const ImageBuffer& image,
                                      const VisionRequestOptions& options = {}) const override;
    [[nodiscard]] OCRResult ocr(const ImageBuffer& image,
                                const std::vector<BoundingBox>& regions = {},
                                const VisionRequestOptions& options = {}) const override;
    [[nodiscard]] GroundingResult ground(const std::string& query,
                                         const ImageBuffer& image,
                                         const VisionRequestOptions& options = {}) const override;
    [[nodiscard]] VisionBackendStatus health() const override;

private:
    std::filesystem::path executable_;

    [[nodiscard]] std::filesystem::path resolve_input_image_path(
        const ImageBuffer& image,
        const VisionRequestOptions& options,
        std::filesystem::path& temp_path,
        std::string& error_message) const;
};

class SceneAssembler {
public:
    [[nodiscard]] static VisualScene fuse(const VisualScene& base_scene,
                                          const OCRResult& ocr_result);
};

enum class VisionBackendSelectionPolicy {
    NativeOnly,
    OcrEnhanced,
    Fused
};

class VisionBackendRegistry {
public:
    explicit VisionBackendRegistry(const StorageLayout& layout = discover_storage_layout(),
                                   ScreenAnalyzer* analyzer = nullptr);

    [[nodiscard]] VisualScene analyze(const ImageBuffer& image,
                                      const VisionRequestOptions& options = {},
                                      VisionBackendSelectionPolicy policy = VisionBackendSelectionPolicy::Fused) const;
    [[nodiscard]] GroundingResult ground(const std::string& query,
                                         const ImageBuffer& image,
                                         const VisionRequestOptions& options = {},
                                         VisionBackendSelectionPolicy policy = VisionBackendSelectionPolicy::Fused) const;
    [[nodiscard]] std::vector<VisionBackendStatus> health_report() const;
    [[nodiscard]] bool ocr_available() const;

private:
    StorageLayout layout_;
    std::shared_ptr<NativeHeuristicVisionBackend> native_backend_;
    std::shared_ptr<TesseractVisionBackend> ocr_backend_;
};

} // namespace cognos
