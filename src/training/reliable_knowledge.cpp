#include "training/reliable_knowledge.h"

#include "common/source_identity.h"
#include "common/storage_paths.h"
#include "common/text_utils.h"
#include "corpus/corpus_store.h"
#include "memory/knowledge_base.h"

#include <sstream>
#include <unordered_set>
#include <vector>

namespace cognos {

namespace {

struct ReliableKnowledgeSeed {
    std::string source_key;
    std::string title;
    std::string topic;
    std::string subtopic;
    std::string source_label;
    std::string source_url;
    std::string answer;
    std::vector<std::string> prompts;
    double source_trust = 0.97;
    double salience = 0.82;
};

std::vector<std::string> extract_keywords(const std::string& text,
                                          std::size_t limit = 10) {
    std::vector<std::string> keywords;
    std::unordered_set<std::string> seen;
    std::istringstream iss(normalize_text(text));
    std::string token;
    while (iss >> token) {
        if (token.size() < 4 || !seen.insert(token).second) {
            continue;
        }
        keywords.push_back(token);
        if (keywords.size() >= limit) {
            break;
        }
    }
    return keywords;
}

std::string join_keywords(const std::vector<std::string>& keywords) {
    std::ostringstream out;
    for (std::size_t index = 0; index < keywords.size(); ++index) {
        if (index > 0) {
            out << ", ";
        }
        out << keywords[index];
    }
    return out.str();
}

const std::vector<ReliableKnowledgeSeed>& reliable_seeds() {
    static const std::vector<ReliableKnowledgeSeed> seeds = {
        {
            "sun_central_star",
            "Sun At The Center Of The Solar System",
            "astronomy",
            "solar_system",
            "NASA Science",
            "https://science.nasa.gov/sun/",
            "The Sun is a star at the center of the solar system, and its gravity holds the solar system together.",
            {
                "What is the Sun?",
                "What is at the center of the solar system?",
                "What holds the solar system together?"
            },
        },
        {
            "earth_third_planet",
            "Earth Position In The Solar System",
            "astronomy",
            "solar_system",
            "NASA",
            "https://science.nasa.gov/earth/",
            "Earth is the third planet from the Sun.",
            {
                "What planet is Earth from the Sun?",
                "Where is Earth in the solar system?",
                "Which planet is third from the Sun?"
            },
        },
        {
            "moon_orbit_rotation",
            "Moon Orbit And Rotation",
            "astronomy",
            "moon",
            "NASA Science",
            "https://science.nasa.gov/wp-content/uploads/2024/01/exploring-the-moon-teachers-guide.pdf",
            "The Moon orbits Earth and rotates at the same rate, so the same face generally points toward Earth.",
            {
                "How does the Moon move relative to Earth?",
                "Why do we usually see the same face of the Moon?",
                "How does the Moon rotate?"
            },
        },
        {
            "milky_way_galaxy",
            "Milky Way Basics",
            "astronomy",
            "galaxies",
            "NASA Science",
            "https://science.nasa.gov/wp-content/uploads/2024/05/hubble-milkywaycore-litho.pdf",
            "The Milky Way is our home galaxy and contains hundreds of billions of stars.",
            {
                "What is the Milky Way?",
                "What galaxy do we live in?",
                "How many stars are in the Milky Way?"
            },
        },
        {
            "genetics_definition",
            "Genetics Definition",
            "biology",
            "genetics",
            "Genome.gov",
            "https://www.genome.gov/genetics-glossary/Genetics",
            "Genetics is the branch of biology that studies inheritance, genes, DNA variation, and their interactions with environmental factors.",
            {
                "What is genetics?",
                "What does genetics study?",
                "What branch of biology studies inheritance?"
            },
        },
        {
            "dna_role",
            "DNA Role",
            "biology",
            "genetics",
            "Genome.gov",
            "https://www.genome.gov/genetics-glossary/DNA",
            "DNA is the molecule that stores and carries genetic information.",
            {
                "What is DNA?",
                "What molecule stores genetic information?",
                "What carries genetic information?"
            },
        },
        {
            "gene_unit_of_heredity",
            "Gene Definition",
            "biology",
            "genetics",
            "Genome.gov",
            "https://www.genome.gov/genetics-glossary/Gene",
            "A gene is a unit of heredity made of DNA.",
            {
                "What is a gene?",
                "What kind of thing is a gene?",
                "What is a gene made of?"
            },
        },
        {
            "mitochondria_atp",
            "Mitochondria And ATP",
            "biology",
            "cell_biology",
            "MedlinePlus Genetics",
            "https://medlineplus.gov/download/genetics/chromosome/mitochondrial-dna.pdf",
            "Mitochondria produce ATP from food energy, and mitochondrial DNA is located in mitochondria.",
            {
                "What do mitochondria do?",
                "What do mitochondria produce?",
                "Where is mitochondrial DNA located?"
            },
        },
        {
            "tcp_service",
            "TCP Service Model",
            "computer_science",
            "networking",
            "RFC 9293",
            "https://www.rfc-editor.org/rfc/rfc9293.pdf",
            "TCP provides a reliable, in-order, byte-stream service to applications.",
            {
                "What does TCP provide to applications?",
                "What kind of service does TCP provide?",
                "Is TCP reliable and ordered?"
            },
        },
        {
            "tcp_uses_ip",
            "TCP Uses IP",
            "computer_science",
            "networking",
            "RFC 9293",
            "https://www.rfc-editor.org/rfc/rfc9293.pdf",
            "TCP uses IP to carry segments as datagrams across networks.",
            {
                "What does TCP use to carry segments?",
                "How are TCP segments carried?",
                "What transport uses IP datagrams for TCP segments?"
            },
        },
        {
            "encryption_ciphertext",
            "Encryption Definition",
            "computer_science",
            "security",
            "NIST IR 7298",
            "https://nvlpubs.nist.gov/nistpubs/Legacy/IR/nistir7298.pdf",
            "Encryption converts plaintext into ciphertext using a cryptographic algorithm and key.",
            {
                "What is encryption?",
                "What does encryption do to plaintext?",
                "What is ciphertext?"
            },
        },
        {
            "hash_fixed_length_digest",
            "Hash Function Output",
            "computer_science",
            "security",
            "NIST IR 7298",
            "https://nvlpubs.nist.gov/nistpubs/Legacy/IR/nistir7298.pdf",
            "A hash function produces a fixed-length digest from input data.",
            {
                "What does a hash function produce?",
                "What is a hash digest?",
                "What does hashing produce?"
            },
        },
        {
            "water_cycle_definition",
            "Water Cycle Definition",
            "earth_science",
            "hydrology",
            "NOAA",
            "https://repository.library.noaa.gov/view/noaa/38623/noaa_38623_DS1.pdf",
            "The water cycle is the movement of water between the atmosphere, land, and oceans.",
            {
                "What is the water cycle?",
                "How does water move through the water cycle?",
                "What does the water cycle describe?"
            },
        },
        {
            "evaporation_water_vapor",
            "Evaporation Produces Water Vapor",
            "earth_science",
            "hydrology",
            "NOAA",
            "https://repository.library.noaa.gov/view/noaa/38623/noaa_38623_DS1.pdf",
            "Evaporation produces water vapor from liquid water.",
            {
                "What does evaporation produce?",
                "What happens during evaporation?",
                "How does liquid water become water vapor?"
            },
        },
        {
            "condensation_liquid_droplets",
            "Condensation Produces Liquid Droplets",
            "earth_science",
            "hydrology",
            "NOAA",
            "https://repository.library.noaa.gov/view/noaa/38623/noaa_38623_DS1.pdf",
            "Condensation turns water vapor into liquid droplets.",
            {
                "What is condensation?",
                "What does condensation produce?",
                "How does water vapor become liquid droplets?"
            },
        },
        {
            "runoff_erosion",
            "Runoff And Soil Erosion",
            "earth_science",
            "erosion",
            "USGS",
            "https://pubs.usgs.gov/tm/18/a1/tm18-a1_v1.1.pdf",
            "Runoff can carry away topsoil and increase soil erosion.",
            {
                "How can runoff affect soil?",
                "What can carry away topsoil?",
                "What increases soil erosion?"
            },
        },
        {
            "si_base_units",
            "SI Base Units",
            "physics",
            "measurement",
            "NIST",
            "https://www.nist.gov/pml/special-publication-330/sp-330-section-1",
            "The SI base units include the meter, kilogram, second, ampere, kelvin, mole, and candela.",
            {
                "What are the SI base units?",
                "Which units are base units in the SI system?",
                "What units does SI use as base units?"
            },
        },
        {
            "meter_length_unit",
            "Meter As A Length Unit",
            "physics",
            "measurement",
            "NIST",
            "https://www.nist.gov/pml/special-publication-330/sp-330-section-1",
            "The meter is the SI base unit of length, and the second is the SI base unit of time.",
            {
                "What does the meter measure?",
                "What is the SI base unit of length?",
                "What is the SI base unit of time?"
            },
        },
        {
            "kelvin_temperature_unit",
            "Kelvin As A Temperature Unit",
            "physics",
            "measurement",
            "NIST",
            "https://www.nist.gov/pml/special-publication-330/sp-330-section-1",
            "The kelvin is the SI base unit of thermodynamic temperature.",
            {
                "What is the SI base unit of temperature?",
                "What does the kelvin measure?",
                "Which SI base unit is used for temperature?"
            },
        },
        {
            "mars_fourth_planet",
            "Mars In The Solar System",
            "astronomy",
            "solar_system",
            "NASA Science",
            "https://science.nasa.gov/mars/",
            "Mars is the fourth planet from the Sun and is often called the Red Planet.",
            {
                "What planet is Mars from the Sun?",
                "What is Mars often called?",
                "Where is Mars in the solar system?"
            },
        },
        {
            "black_hole_gravity",
            "Black Hole Gravity",
            "astronomy",
            "black_holes",
            "NASA Science",
            "https://science.nasa.gov/universe/black-holes/",
            "A black hole is an object whose gravity is so strong that not even light can escape from inside its event horizon.",
            {
                "What is a black hole?",
                "Why can't light escape a black hole?",
                "What makes black holes unusual?"
            },
        },
        {
            "rna_role",
            "RNA Role",
            "biology",
            "genetics",
            "Genome.gov",
            "https://www.genome.gov/genetics-glossary/RNA",
            "RNA is a nucleic acid that helps express genetic information and can help direct protein synthesis.",
            {
                "What is RNA?",
                "What does RNA do?",
                "How does RNA relate to genetic information?"
            },
        },
        {
            "chromosome_definition",
            "Chromosome Definition",
            "biology",
            "genetics",
            "Genome.gov",
            "https://www.genome.gov/genetics-glossary/Chromosome",
            "A chromosome is a threadlike structure of DNA and protein that carries genetic information in cells.",
            {
                "What is a chromosome?",
                "What carries genetic information in cells?",
                "What are chromosomes made of?"
            },
        },
        {
            "photosynthesis_uses_light",
            "Photosynthesis Uses Light Energy",
            "biology",
            "plant_biology",
            "NASA Climate Kids",
            "https://climatekids.nasa.gov/plants-carbon/",
            "Photosynthesis uses light energy to help convert carbon dioxide and water into sugars in plants.",
            {
                "What does photosynthesis use?",
                "What energy source does photosynthesis use?",
                "How do plants use light during photosynthesis?"
            },
        },
        {
            "dns_maps_names",
            "DNS Maps Domain Names",
            "computer_science",
            "networking",
            "RFC 1035",
            "https://www.rfc-editor.org/rfc/rfc1035.pdf",
            "The Domain Name System maps domain names to data such as IP addresses using resource records.",
            {
                "What does DNS do?",
                "How are domain names mapped to IP addresses?",
                "What system maps domain names?"
            },
        },
        {
            "http_request_response",
            "HTTP Request Response Model",
            "computer_science",
            "web",
            "RFC 9110",
            "https://www.rfc-editor.org/rfc/rfc9110.pdf",
            "HTTP is a stateless application protocol in which a client sends a request and receives a response from a server.",
            {
                "What is HTTP?",
                "How does HTTP work at a high level?",
                "What does an HTTP client receive from a server?"
            },
        },
        {
            "public_key_cryptography",
            "Public Key Cryptography",
            "computer_science",
            "security",
            "NIST IR 7298",
            "https://nvlpubs.nist.gov/nistpubs/Legacy/IR/nistir7298.pdf",
            "Public key cryptography uses a public key and a corresponding private key for cryptographic operations.",
            {
                "What is public key cryptography?",
                "How many keys does public key cryptography use?",
                "What is the difference between a public key and a private key?"
            },
        },
        {
            "digital_signature_authenticity",
            "Digital Signature Purpose",
            "computer_science",
            "security",
            "NIST IR 7298",
            "https://nvlpubs.nist.gov/nistpubs/Legacy/IR/nistir7298.pdf",
            "A digital signature helps provide data origin authentication and integrity.",
            {
                "What does a digital signature provide?",
                "Why are digital signatures used?",
                "What security properties do digital signatures support?"
            },
        },
        {
            "plate_tectonics_lithosphere",
            "Tectonic Plates In The Lithosphere",
            "earth_science",
            "geology",
            "USGS",
            "https://pubs.usgs.gov/gip/dynamic/dynamic.html",
            "Tectonic plates are large slabs of Earth's lithosphere that move slowly over the asthenosphere.",
            {
                "What are tectonic plates?",
                "Where are tectonic plates located?",
                "What part of Earth do tectonic plates belong to?"
            },
        },
        {
            "earthquake_energy_release",
            "Earthquakes Release Energy",
            "earth_science",
            "geology",
            "USGS",
            "https://pubs.usgs.gov/gip/dynamic/dynamic.html",
            "An earthquake is the shaking of the ground caused by the sudden release of energy in Earth's crust.",
            {
                "What is an earthquake?",
                "What causes an earthquake?",
                "Why does the ground shake during an earthquake?"
            },
        },
        {
            "precipitation_returns_water",
            "Precipitation Returns Water",
            "earth_science",
            "hydrology",
            "NOAA",
            "https://repository.library.noaa.gov/view/noaa/38623/noaa_38623_DS1.pdf",
            "Precipitation returns water from the atmosphere to Earth's surface as rain, snow, sleet, or hail.",
            {
                "What does precipitation do in the water cycle?",
                "How does water return from the atmosphere to Earth's surface?",
                "What forms can precipitation take?"
            },
        },
        {
            "weather_vs_climate",
            "Weather And Climate Difference",
            "earth_science",
            "climate",
            "NOAA",
            "https://www.noaa.gov/education/resource-collections/climate/weather-atmosphere/weather-or-climate",
            "Weather describes short-term atmospheric conditions, while climate describes the long-term patterns of weather in a region.",
            {
                "What is the difference between weather and climate?",
                "Is weather the same as climate?",
                "What does climate describe?"
            },
        },
        {
            "greenhouse_gases_trap_heat",
            "Greenhouse Gases Trap Heat",
            "earth_science",
            "climate",
            "NOAA",
            "https://cdn.oceanservice.noaa.gov/oceanserviceprod/education/discoverclimate/noaa_complete-activity-book.pdf",
            "Greenhouse gases trap heat in Earth's atmosphere and help warm the planet.",
            {
                "What do greenhouse gases do?",
                "How do greenhouse gases affect Earth's temperature?",
                "Why do greenhouse gases matter for climate?"
            },
        },
    };
    return seeds;
}

} // namespace

ReliableKnowledgeSeeder::ReliableKnowledgeSeeder(StorageLayout layout)
    : layout_(std::move(layout)) {}

ReliableKnowledgeSeedReport ReliableKnowledgeSeeder::seed(
    KnowledgeBase& kb,
    const std::shared_ptr<CorpusStore>& store) const {
    ReliableKnowledgeSeedReport report;
    int document_index = 0;
    const bool use_store = store != nullptr && store->is_open();
    const bool had_transaction = use_store && store->write_transaction_active();
    const bool started_transaction =
        use_store && !had_transaction && store->begin_write_transaction();
    const auto rollback_transaction = [&]() {
        if (started_transaction) {
            (void)store->rollback_write_transaction();
        }
    };
    const auto commit_transaction = [&]() {
        if (started_transaction) {
            (void)store->commit_write_transaction();
        }
    };

    for (const auto& seed : reliable_seeds()) {
        MemoryMetadata metadata;
        metadata.source_id = "reliable/" + seed.source_key;
        metadata.source_type = "reliable_knowledge_fact";
        metadata.source_path = seed.source_url;
        metadata.author = seed.source_label;
        metadata.title = seed.title;
        metadata.topic = seed.topic;
        metadata.subtopic = seed.subtopic;
        metadata.language = "english";
        metadata.source_trust = seed.source_trust;
        metadata.salience = seed.salience;

        if (kb.remember_semantic(metadata.source_id,
                                 seed.answer,
                                 metadata,
                                 24.0)) {
            ++report.semantic_memories;
        }

        for (const auto& prompt : seed.prompts) {
            if (kb.remember_procedural(prompt,
                                       seed.answer,
                                       metadata,
                                       22.0)) {
                ++report.procedural_memories;
            }
        }

        if (use_store) {
            CorpusDocument document;
            document.source_id = normalize_source_id(metadata.source_id, metadata.source_path, metadata.title);
            document.source_path = metadata.source_path;
            document.title = seed.title;
            document.author = seed.source_label;
            document.topic = seed.topic;
            document.subtopic = seed.subtopic;
            document.language = "english";
            document.source_type = "reliable_knowledge_fact";
            document.extraction_method = "curated_seed";
            document.summary = seed.answer.substr(0, 280);
            document.quality_score = seed.source_trust;
            if (!store->upsert_document(document)) {
                rollback_transaction();
                return report;
            }

            CorpusChunk chunk;
            chunk.id = document.source_id + "#" + std::to_string(++document_index);
            chunk.source_id = document.source_id;
            chunk.chunk_index = 1;
            chunk.page_start = 1;
            chunk.page_end = 1;
            chunk.instruction = seed.prompts.empty() ? ("What is " + seed.title + "?") : seed.prompts.front();
            chunk.content = seed.answer + "\nSource: " + seed.source_label + " | URL: " + seed.source_url;
            chunk.keywords = join_keywords(extract_keywords(
                seed.title + " " + seed.topic + " " + seed.subtopic + " " + seed.answer));
            chunk.confidence = seed.source_trust;
            if (!store->upsert_chunk(chunk)) {
                rollback_transaction();
                return report;
            }
            ++report.documents;
        }
    }

    if (use_store) {
        if (!store->finalize_document_statistics()) {
            rollback_transaction();
            return report;
        }
        commit_transaction();
    }
    return report;
}

} // namespace cognos
