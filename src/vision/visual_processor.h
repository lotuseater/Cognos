#pragma once

#include "training/trainer.h"

#include <cstdint>
#include <filesystem>
#include <optional>
#include <span>
#include <string>
#include <vector>

namespace cognos {

struct VisualZone {
    std::string label;
    int x = 0;
    int y = 0;
    int width = 0;
    int height = 0;
    float edge_density = 0.0F;
    float brightness = 0.0F;
    float colorfulness = 0.0F;
    float coverage_ratio = 0.0F;
    float center_x_norm = 0.5F;
    float center_y_norm = 0.5F;
    std::vector<float> avg_rgb;
};

struct VisualFact {
    std::string predicate;
    std::string text;
    double confidence = 0.0;
};

class ImageBuffer {
public:
    ImageBuffer(int w, int h);

    [[nodiscard]] static std::optional<ImageBuffer> load_from_file(
        const std::filesystem::path& path,
        std::string* error_message = nullptr);

    void simulate_screen_capture();
    bool save_to_ppm(const std::filesystem::path& path,
                     std::string* error_message = nullptr) const;
    void fill(std::uint8_t r, std::uint8_t g, std::uint8_t b);
    void set_pixel(int x, int y, std::uint8_t r, std::uint8_t g, std::uint8_t b);
    [[nodiscard]] int get_width() const;
    [[nodiscard]] int get_height() const;
    [[nodiscard]] std::span<const std::uint8_t> get_pixels() const;
    [[nodiscard]] VisualZone extract_zone(const std::string& label, int x, int y, int w, int h) const;

private:
    std::vector<std::uint8_t> pixels_;
    int width_;
    int height_;
};

class ScreenAnalyzer {
public:
    void analyze_screen(const ImageBuffer& img);
    [[nodiscard]] Tensor encode_zone(const VisualZone& zone) const;
    [[nodiscard]] const std::vector<VisualZone>& get_zones() const;
    [[nodiscard]] std::vector<VisualFact> infer_facts() const;

private:
    std::vector<VisualZone> current_zones_;
};

} // namespace cognos
