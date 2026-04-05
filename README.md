# Cognos: Neuro-Symbolic Cognitive Engine (C++)

Cognos is a high-performance C++ hybrid AI architecture that blends Large Language Models (LLMs) with Formal Logic Solvers (Prolog/ASP). It implements a "Propose and Dispose" refinement loop, where the LLM proposes actions or state updates, and the logic solver strictly validates them.

## Core Concepts
1. **System 1 (LLM Proposer):** Generates hypotheses, logical rules, and natural language plans.
2. **System 2 (Logic Validator):** A tightly integrated Logic Bridge engine that validates the LLM's proposals for consistency.
3. **Jaynesian Probability:** Confidence is measured in decibels (db) to bridge probability and logical facts.
4. **Advanced Memory:** Persistent Semantic and Episodic memory models.

## Setup & Build (CMake)
`ash
mkdir build
cd build
cmake ..
cmake --build .
`

## Running Prototype
`ash
./build/Debug/CognosEngine.exe
`
