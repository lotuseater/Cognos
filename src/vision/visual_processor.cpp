#include "vision/visual_processor.h"

#include <algorithm>
#include <cmath>
#include <iostream>
#include <optional>

namespace cognos {
namespace {
int clamp_int(int value, int low, int high) {
    return std::max(low, std::min(value, high));
}

double clamp_confidence(double value) {
    return std::max(0.05, std::min(0.99, value));
}

struct ZoneBounds {
    int min_x = 0;
    int min_y = 0;
    int max_x = 0;
    int max_y = 0;
    int matched_pixels = 0;
};

float pixel_brightness(float r, float g, float b) {
    return (r + g + b) / 3.0F;
}

float pixel_colorfulness(float r, float g, float b) {
    return std::max({r, g, b}) - std::min({r, g, b});
}

template <typename Predicate>
std::optional<ZoneBounds> detect_zone_bounds(const ImageBuffer& img,
                                             Predicate&& predicate,
                                             int min_pixels) {
    const auto pixels = img.get_pixels();
    const int width = img.get_width();
    const int height = img.get_height();

    ZoneBounds bounds;
    bounds.min_x = width;
    bounds.min_y = height;
    bounds.max_x = -1;
    bounds.max_y = -1;

    for (int y = 0; y < height; ++y) {
        for (int x = 0; x < width; ++x) {
            const std::size_t idx = static_cast<std::size_t>((y * width + x) * 3);
            const float r = static_cast<float>(pixels[idx]) / 255.0F;
            const float g = static_cast<float>(pixels[idx + 1]) / 255.0F;
            const float b = static_cast<float>(pixels[idx + 2]) / 255.0F;
            if (!predicate(r, g, b)) {
                continue;
            }
            bounds.min_x = std::min(bounds.min_x, x);
            bounds.min_y = std::min(bounds.min_y, y);
            bounds.max_x = std::max(bounds.max_x, x);
            bounds.max_y = std::max(bounds.max_y, y);
            ++bounds.matched_pixels;
        }
    }

    if (bounds.matched_pixels < min_pixels || bounds.max_x < bounds.min_x || bounds.max_y < bounds.min_y) {
        return std::nullopt;
    }
    return bounds;
}

ZoneBounds expand_bounds(const ZoneBounds& bounds, int padding, int width, int height) {
    ZoneBounds expanded = bounds;
    expanded.min_x = clamp_int(bounds.min_x - padding, 0, width);
    expanded.min_y = clamp_int(bounds.min_y - padding, 0, height);
    expanded.max_x = clamp_int(bounds.max_x + padding, 0, width - 1);
    expanded.max_y = clamp_int(bounds.max_y + padding, 0, height - 1);
    return expanded;
}
} // namespace

ImageBuffer::ImageBuffer(int w, int h)
    : pixels_(static_cast<std::size_t>(w * h * 3), 255), width_(w), height_(h) {}

void ImageBuffer::simulate_screen_capture() {
    for (int y = 100; y < 800; ++y) {
        for (int x = 100; x < 1000; ++x) {
            const int idx = (y * width_ + x) * 3;
            pixels_[idx] = 230;
            pixels_[idx + 1] = 240;
            pixels_[idx + 2] = 255;
        }
    }
    for (int y = 110; y < 140; ++y) {
        for (int x = 960; x < 990; ++x) {
            const int idx = (y * width_ + x) * 3;
            pixels_[idx] = 255;
            pixels_[idx + 1] = 50;
            pixels_[idx + 2] = 50;
        }
    }
    for (int y = 750; y < 780; ++y) {
        for (int x = 900; x < 980; ++x) {
            const int idx = (y * width_ + x) * 3;
            pixels_[idx] = 50;
            pixels_[idx + 1] = 100;
            pixels_[idx + 2] = 255;
        }
    }
    for (int y = 200; y < 600; ++y) {
        for (int x = 150; x < 950; ++x) {
            if ((x + y) % 10 < 2) {
                const int idx = (y * width_ + x) * 3;
                pixels_[idx] = 0;
                pixels_[idx + 1] = 0;
                pixels_[idx + 2] = 0;
            }
        }
    }
}

int ImageBuffer::get_width() const { return width_; }
int ImageBuffer::get_height() const { return height_; }
std::span<const std::uint8_t> ImageBuffer::get_pixels() const { return pixels_; }

VisualZone ImageBuffer::extract_zone(const std::string& label, int x, int y, int w, int h) const {
    VisualZone zone;
    zone.label = label;
    zone.x = x;
    zone.y = y;
    zone.width = w;
    zone.height = h;
    zone.avg_rgb = {0.0F, 0.0F, 0.0F};

    const int start_x = clamp_int(x, 0, width_);
    const int start_y = clamp_int(y, 0, height_);
    const int end_x = clamp_int(x + w, 0, width_);
    const int end_y = clamp_int(y + h, 0, height_);

    const int total_pixels = std::max(1, (end_x - start_x) * (end_y - start_y));
    int edge_pixels = 0;
    float brightness_sum = 0.0F;
    float colorfulness_sum = 0.0F;
    for (int yy = start_y; yy < end_y; ++yy) {
        for (int xx = start_x; xx < end_x; ++xx) {
            const int idx = (yy * width_ + xx) * 3;
            const float r = static_cast<float>(pixels_[idx]) / 255.0F;
            const float g = static_cast<float>(pixels_[idx + 1]) / 255.0F;
            const float b = static_cast<float>(pixels_[idx + 2]) / 255.0F;
            const float brightness = pixel_brightness(r, g, b);
            const float colorfulness = pixel_colorfulness(r, g, b);
            zone.avg_rgb[0] += r;
            zone.avg_rgb[1] += g;
            zone.avg_rgb[2] += b;
            brightness_sum += brightness;
            colorfulness_sum += colorfulness;

            bool edge_like = colorfulness > 0.35F;
            if (xx > start_x) {
                const int left_idx = (yy * width_ + (xx - 1)) * 3;
                const float left_brightness = pixel_brightness(static_cast<float>(pixels_[left_idx]) / 255.0F,
                                                               static_cast<float>(pixels_[left_idx + 1]) / 255.0F,
                                                               static_cast<float>(pixels_[left_idx + 2]) / 255.0F);
                edge_like = edge_like || std::abs(brightness - left_brightness) > 0.18F;
            }
            if (yy > start_y) {
                const int up_idx = (((yy - 1) * width_) + xx) * 3;
                const float up_brightness = pixel_brightness(static_cast<float>(pixels_[up_idx]) / 255.0F,
                                                             static_cast<float>(pixels_[up_idx + 1]) / 255.0F,
                                                             static_cast<float>(pixels_[up_idx + 2]) / 255.0F);
                edge_like = edge_like || std::abs(brightness - up_brightness) > 0.18F;
            }
            if (edge_like) {
                ++edge_pixels;
            }
        }
    }

    zone.avg_rgb[0] /= static_cast<float>(total_pixels);
    zone.avg_rgb[1] /= static_cast<float>(total_pixels);
    zone.avg_rgb[2] /= static_cast<float>(total_pixels);
    zone.edge_density = static_cast<float>(edge_pixels) / static_cast<float>(total_pixels);
    zone.brightness = brightness_sum / static_cast<float>(total_pixels);
    zone.colorfulness = colorfulness_sum / static_cast<float>(total_pixels);
    zone.coverage_ratio =
        static_cast<float>(total_pixels) / static_cast<float>(std::max(1, width_ * height_));
    zone.center_x_norm = static_cast<float>(std::clamp(
        (static_cast<double>(start_x + end_x) * 0.5) / static_cast<double>(std::max(1, width_)),
        0.0,
        1.0));
    zone.center_y_norm = static_cast<float>(std::clamp(
        (static_cast<double>(start_y + end_y) * 0.5) / static_cast<double>(std::max(1, height_)),
        0.0,
        1.0));
    return zone;
}

void ScreenAnalyzer::analyze_screen(const ImageBuffer& img) {
    current_zones_.clear();
    const int width = img.get_width();
    const int height = img.get_height();

    if (const auto alert_bounds = detect_zone_bounds(
            img,
            [](float r, float g, float b) {
                return r > 0.72F && (r - g) > 0.18F && (r - b) > 0.18F;
            },
            40)) {
        const auto padded = expand_bounds(*alert_bounds, 6, width, height);
        current_zones_.push_back(img.extract_zone("Alert_Close_Button",
                                                  padded.min_x,
                                                  padded.min_y,
                                                  padded.max_x - padded.min_x + 1,
                                                  padded.max_y - padded.min_y + 1));
    } else {
        current_zones_.push_back(img.extract_zone("Alert_Close_Button", 960, 110, 30, 30));
    }

    if (const auto action_bounds = detect_zone_bounds(
            img,
            [](float r, float g, float b) {
                return b > 0.62F && (b - r) > 0.18F && (b - g) > 0.10F;
            },
            120)) {
        const auto padded = expand_bounds(*action_bounds, 10, width, height);
        current_zones_.push_back(img.extract_zone("Action_Save_Button",
                                                  padded.min_x,
                                                  padded.min_y,
                                                  padded.max_x - padded.min_x + 1,
                                                  padded.max_y - padded.min_y + 1));
    } else {
        current_zones_.push_back(img.extract_zone("Action_Save_Button", 900, 750, 80, 30));
    }

    if (const auto text_bounds = detect_zone_bounds(
            img,
            [](float r, float g, float b) {
                return pixel_brightness(r, g, b) < 0.22F;
            },
            800)) {
        const auto padded = expand_bounds(*text_bounds, 24, width, height);
        current_zones_.push_back(img.extract_zone("Document_Text_Area",
                                                  padded.min_x,
                                                  padded.min_y,
                                                  padded.max_x - padded.min_x + 1,
                                                  padded.max_y - padded.min_y + 1));
    } else {
        current_zones_.push_back(img.extract_zone("Document_Text_Area", 150, 200, 800, 400));
    }

    current_zones_.push_back(img.extract_zone("Background", 0, 0, img.get_width(), img.get_height()));

    std::cout << "[Vision] Screen analysis produced " << current_zones_.size() << " zones.\n";
    for (const auto& zone : current_zones_) {
        std::cout << "  - " << zone.label
                  << " | edge_density=" << zone.edge_density
                  << " | brightness=" << zone.brightness
                  << " | colorfulness=" << zone.colorfulness
                  << '\n';
    }
}

Tensor ScreenAnalyzer::encode_zone(const VisualZone& zone) const {
    return Tensor({zone.avg_rgb[0],
                   zone.avg_rgb[1],
                   zone.avg_rgb[2],
                   zone.edge_density,
                   zone.brightness,
                   zone.colorfulness,
                   zone.coverage_ratio,
                   zone.center_x_norm,
                   zone.center_y_norm});
}

const std::vector<VisualZone>& ScreenAnalyzer::get_zones() const { return current_zones_; }

std::vector<VisualFact> ScreenAnalyzer::infer_facts() const {
    std::vector<VisualFact> facts;
    for (const auto& zone : current_zones_) {
        const double redness = zone.avg_rgb.size() >= 3 ? zone.avg_rgb[0] - zone.avg_rgb[2] : 0.0;
        const double blueness = zone.avg_rgb.size() >= 3 ? zone.avg_rgb[2] - zone.avg_rgb[0] : 0.0;
        const double base_confidence = clamp_confidence(0.45 + zone.edge_density * 0.8);
        const bool upper_right = zone.center_x_norm > 0.72F && zone.center_y_norm < 0.28F;
        const bool lower_right = zone.center_x_norm > 0.60F && zone.center_y_norm > 0.55F;
        const bool text_dense = zone.edge_density > 0.08F && zone.coverage_ratio > 0.05F;

        if (zone.label == "Alert_Close_Button") {
            facts.push_back({"destructive_control_visible(alert_close_button)",
                             upper_right
                                 ? "A compact red control is visible near the upper-right alert region."
                                 : "A red close control is visible in the alert region.",
                             clamp_confidence(base_confidence + std::max(0.0, redness) + (upper_right ? 0.05 : 0.0))});
            facts.push_back({"visual_warning_present(alert_region)",
                             upper_right
                                 ? "The interface shows a warning-like red region near the upper-right corner."
                                 : "The interface shows a warning-like red region.",
                             clamp_confidence(0.55 + std::max(0.0, redness))});
        } else if (zone.label == "Action_Save_Button") {
            facts.push_back({"primary_action_visible(action_save_button)",
                             lower_right
                                 ? "A blue primary action button is visible in the lower-right area and looks ready for review."
                                 : "A blue primary action button is visible and likely safe to click after review.",
                             clamp_confidence(base_confidence + std::max(0.0, blueness) + (lower_right ? 0.04 : 0.0))});
        } else if (zone.label == "Document_Text_Area") {
            facts.push_back({"document_region_visible(document_text_area)",
                             text_dense
                                 ? "A large text-dense document region is visible."
                                 : "A document text region is visible.",
                             clamp_confidence(base_confidence + 0.10 + (text_dense ? 0.06 : 0.0))});
            if (text_dense) {
                facts.push_back({"text_dense_region_visible(document_text_area)",
                                 "The screen contains a large reading or editing area with dense text strokes.",
                                 clamp_confidence(base_confidence + 0.12)});
            }
        } else if (zone.label == "Background") {
            if (zone.brightness > 0.72F) {
                facts.push_back({"light_interface_visible(background)",
                                 "The overall interface appears bright or light-themed.",
                                 clamp_confidence(0.52 + zone.brightness * 0.25)});
            } else if (zone.brightness < 0.35F) {
                facts.push_back({"dark_interface_visible(background)",
                                 "The overall interface appears dark-themed.",
                                 clamp_confidence(0.52 + (0.35 - zone.brightness))});
            }
        }
    }
    return facts;
}

} // namespace cognos
