#include "vision/visual_processor.h"
#include <iostream>
#include <random>
#include <algorithm>

namespace cognos {

ImageBuffer::ImageBuffer(int w, int h) : width(w), height(h) {
    pixels.resize(w * h * 3, 255); // White background
}

void ImageBuffer::simulate_screen_capture() {
    // Simulate a "Browser Window" in the center of the screen
    for (int y = height / 4; y < height * 3 / 4; ++y) {
        for (int x = width / 4; x < width * 3 / 4; ++x) {
            int idx = (y * width + x) * 3;
            pixels[idx] = 50;     // R
            pixels[idx+1] = 50;   // G
            pixels[idx+2] = 200;  // B (Blue window)
        }
    }
    
    // Simulate a "Button" in the top right
    for (int y = 10; y < 50; ++y) {
        for (int x = width - 100; x < width - 10; ++x) {
            int idx = (y * width + x) * 3;
            pixels[idx] = 200;    // R (Red Button)
            pixels[idx+1] = 50;
            pixels[idx+2] = 50;
        }
    }
}

VisualZone ImageBuffer::extract_zone(const std::string& label, int zx, int zy, int zw, int zh) const {
    VisualZone zone;
    zone.label = label;
    zone.x = zx; zone.y = zy; zone.width = zw; zone.height = zh;
    zone.avg_rgb = {0.0f, 0.0f, 0.0f};
    
    int edge_pixels = 0;
    int total_pixels = zw * zh;
    
    // Optimized SIMD-ready block (conceptually)
    for (int y = zy; y < zy + zh; ++y) {
        for (int x = zx; x < zx + zw; ++x) {
            if (x >= width || y >= height) continue;
            int idx = (y * width + x) * 3;
            
            float r = pixels[idx] / 255.0f;
            float g = pixels[idx+1] / 255.0f;
            float b = pixels[idx+2] / 255.0f;
            
            zone.avg_rgb[0] += r;
            zone.avg_rgb[1] += g;
            zone.avg_rgb[2] += b;
            
            // Simple edge detection heuristic (high contrast)
            if ((r > 0.5f && b < 0.5f) || (b > 0.5f && r < 0.5f)) edge_pixels++;
        }
    }
    
    if (total_pixels > 0) {
        zone.avg_rgb[0] /= total_pixels;
        zone.avg_rgb[1] /= total_pixels;
        zone.avg_rgb[2] /= total_pixels;
        zone.edge_density = (float)edge_pixels / total_pixels;
    }
    
    return zone;
}

void ScreenAnalyzer::analyze_screen(const ImageBuffer& img) {
    current_zones.clear();
    std::cout << "\n[Vision] Analyzing 1080p Screen Capture...\n";
    
    // Simulate dividing the screen into meaningful UI zones
    int w = img.get_width();
    int h = img.get_height();
    
    current_zones.push_back(img.extract_zone("TopBar", 0, 0, w, 60));
    current_zones.push_back(img.extract_zone("MainContent", w/4, h/4, w/2, h/2));
    current_zones.push_back(img.extract_zone("Sidebar_Right", w - 200, 60, 200, h - 60));
    
    for (const auto& zone : current_zones) {
        std::cout << "  -> Detected Zone: [" << zone.label << "] Edge Density: " << (zone.edge_density * 100) << "%\n";
        if (zone.avg_rgb[0] > 0.6f && zone.avg_rgb[1] < 0.4f && zone.avg_rgb[2] < 0.4f) {
            std::cout << "     * High Red intensity detected (Possible Alert/Close Button)\n";
        }
    }
}

std::shared_ptr<Tensor> ScreenAnalyzer::encode_zone(const VisualZone& zone) {
    // Flattens the visual features into a format the C++ Autograd system can process
    // Simulating a fast Linear Projection (Vision Transformer Patch Embedding)
    std::vector<float> features = {
        zone.avg_rgb[0], zone.avg_rgb[1], zone.avg_rgb[2], zone.edge_density
    };
    return std::make_shared<Tensor>(features, false);
}

} // namespace cognos
