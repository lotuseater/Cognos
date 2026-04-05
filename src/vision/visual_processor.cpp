#include "vision/visual_processor.h"
#include <iostream>
#include <random>
#include <algorithm>

namespace cognos {

ImageBuffer::ImageBuffer(int w, int h) : width(w), height(h) {
    pixels.resize(w * h * 3, 255); 
}

void ImageBuffer::simulate_screen_capture() {
    // 1. Browser Window (Informational Blue)
    for (int y = 100; y < 800; ++y) {
        for (int x = 100; x < 1000; ++x) {
            int idx = (y * width + x) * 3;
            pixels[idx] = 230; pixels[idx+1] = 240; pixels[idx+2] = 255; 
        }
    }
    
    // 2. Red Close Button (Top-Right of window)
    for (int y = 110; y < 140; ++y) {
        for (int x = 960; x < 990; ++x) {
            int idx = (y * width + x) * 3;
            pixels[idx] = 255; pixels[idx+1] = 50; pixels[idx+2] = 50;
        }
    }

    // 3. Blue Save Button (Bottom-Right of window)
    for (int y = 750; y < 780; ++y) {
        for (int x = 900; x < 980; ++x) {
            int idx = (y * width + x) * 3;
            pixels[idx] = 50; pixels[idx+1] = 100; pixels[idx+2] = 255;
        }
    }

    // 4. Text Area (High Edge Density simulation)
    for (int y = 200; y < 600; ++y) {
        for (int x = 150; x < 950; ++x) {
            if ((x + y) % 10 < 2) { 
                int idx = (y * width + x) * 3;
                pixels[idx] = 0; pixels[idx+1] = 0; pixels[idx+2] = 0;
            }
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
    std::cout << "\n[Vision] Performing deep screen analysis...\n";
    
    current_zones.push_back(img.extract_zone("Alert_Close_Button", 960, 110, 30, 30));
    current_zones.push_back(img.extract_zone("Action_Save_Button", 900, 750, 80, 30));
    current_zones.push_back(img.extract_zone("Document_Text_Area", 150, 200, 800, 400));
    current_zones.push_back(img.extract_zone("Background", 0, 0, img.get_width(), img.get_height()));
    
    for (auto& zone : current_zones) {
        std::cout << "  -> Analyzed [" << zone.label << "]: ";
        std::cout << "Edges: " << (int)(zone.edge_density * 100) << "%\n";
        
        if (zone.avg_rgb[0] > 0.8f && zone.avg_rgb[1] < 0.3f && zone.label == "Alert_Close_Button") {
            std::cout << "     [CAUTION] Critical destructive action detected.\n";
        }
    }
}

std::shared_ptr<Tensor> ScreenAnalyzer::encode_zone(const VisualZone& zone) {
    std::vector<float> features = { zone.avg_rgb[0], zone.avg_rgb[1], zone.avg_rgb[2], zone.edge_density };
    return std::make_shared<Tensor>(features, false);
}

} // namespace cognos
