#pragma once
#include <string>
#include <memory>
#include "memory/knowledge_base.h"

namespace cognos {

class Agent {
protected:
    std::string name;
    std::shared_ptr<KnowledgeBase> shared_kb;
public:
    Agent(std::string name, std::shared_ptr<KnowledgeBase> kb) : name(std::move(name)), shared_kb(kb) {}
    virtual ~Agent() = default;

    std::string get_name() const { return name; }
    virtual std::string process(const std::string& input) = 0;
};

} // namespace cognos
