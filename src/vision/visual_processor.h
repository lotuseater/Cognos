#pragma once
#include <vector>
#include <cstdint>
#include <string>
#include <span>
#include <memory>
#include "training/trainer.h"

namespace cognos {

struct VisualZone {
    std::string label;
    int x, y, width, height;
    float edge_density; // Simulates UI element detection
    std::vector<float> avg_rgb; // Simulates basic feature extraction
};

class ImageBuffer {
    std::vector<uint8_t> pixels; // Interleaved RGB
    int width, height;

public:
    ImageBuffer(int w, int h);
    void simulate_screen_capture(); // Mocks filling the screen with a "window"
    
    int get_width() const { return width; }
    int get_height() const { return height; }
    std::span<const uint8_t> get_pixels() const { return pixels; }
    
    // Fast O(1) zone extraction simulator
    VisualZone extract_zone(const std::string& label, int x, int y, int w, int h) const;
};

class ScreenAnalyzer {
    std::vector<VisualZone> current_zones;
public:
    void analyze_screen(const ImageBuffer& img);
    
    // Convert a visual zone into a System 1 Tensor feature (simulating a Vision Transformer projection)
    std::shared_ptr<Tensor> encode_zone(const VisualZone& zone);
    
    const std::vector<VisualZone>& get_zones() const { return current_zones; }
};

} // namespace cognos
