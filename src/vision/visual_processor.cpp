#include "vision/visual_processor.h"

#include <algorithm>
#include <iostream>

namespace cognos {
namespace {

int clamp_int(int value, int low, int high) {
    return std::max(low, std::min(value, high));
}

} // namespace

ImageBuffer::ImageBuffer(int w, int h) : pixels_(static_cast<std::size_t>(w * h * 3), 255), width_(w), height_(h) {}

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

int ImageBuffer::get_width() const {
    return width_;
}

int ImageBuffer::get_height() const {
    return height_;
}

std::span<const std::uint8_t> ImageBuffer::get_pixels() const {
    return pixels_;
}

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

    for (int yy = start_y; yy < end_y; ++yy) {
        for (int xx = start_x; xx < end_x; ++xx) {
            const int idx = (yy * width_ + xx) * 3;
            const float r = static_cast<float>(pixels_[idx]) / 255.0F;
            const float g = static_cast<float>(pixels_[idx + 1]) / 255.0F;
            const float b = static_cast<float>(pixels_[idx + 2]) / 255.0F;

            zone.avg_rgb[0] += r;
            zone.avg_rgb[1] += g;
            zone.avg_rgb[2] += b;

            if ((r > 0.6F && b < 0.4F) || (b > 0.6F && r < 0.4F)) {
                ++edge_pixels;
            }
        }
    }

    zone.avg_rgb[0] /= static_cast<float>(total_pixels);
    zone.avg_rgb[1] /= static_cast<float>(total_pixels);
    zone.avg_rgb[2] /= static_cast<float>(total_pixels);
    zone.edge_density = static_cast<float>(edge_pixels) / static_cast<float>(total_pixels);
    return zone;
}

void ScreenAnalyzer::analyze_screen(const ImageBuffer& img) {
    current_zones_.clear();
    current_zones_.push_back(img.extract_zone("Alert_Close_Button", 960, 110, 30, 30));
    current_zones_.push_back(img.extract_zone("Action_Save_Button", 900, 750, 80, 30));
    current_zones_.push_back(img.extract_zone("Document_Text_Area", 150, 200, 800, 400));
    current_zones_.push_back(img.extract_zone("Background", 0, 0, img.get_width(), img.get_height()));

    std::cout << "[Vision] Screen analysis produced " << current_zones_.size() << " zones.\n";
    for (const auto& zone : current_zones_) {
        std::cout << "  - " << zone.label << " | edge_density=" << zone.edge_density << '\n';
    }
}

Tensor ScreenAnalyzer::encode_zone(const VisualZone& zone) const {
    return Tensor({zone.avg_rgb[0], zone.avg_rgb[1], zone.avg_rgb[2], zone.edge_density});
}

const std::vector<VisualZone>& ScreenAnalyzer::get_zones() const {
    return current_zones_;
}

} // namespace cognos
