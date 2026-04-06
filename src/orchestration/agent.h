#pragma once

#include "memory/knowledge_base.h"

#include <memory>
#include <string>
#include <utility>

namespace cognos {

class Agent {
public:
    Agent(std::string name, std::shared_ptr<KnowledgeBase> kb)
        : name_(std::move(name)), shared_kb_(std::move(kb)) {}
    virtual ~Agent() = default;

    [[nodiscard]] std::string get_name() const { return name_; }
    virtual std::string process(const std::string& input) = 0;

protected:
    std::string name_;
    std::shared_ptr<KnowledgeBase> shared_kb_;
};

} // namespace cognos
