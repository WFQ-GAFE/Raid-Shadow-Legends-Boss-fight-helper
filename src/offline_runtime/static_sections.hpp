#pragma once

#include "static_dump.hpp"
#include <functional>
#include <string>
#include <vector>

// "static-data": parts of the copied static data as JSON, for research and for
// features that list the game's own definitions (daily quests). parameter is a
// comma-separated list:
//   "fields"        the names and types of StaticData's fields;
//   "Name"          a StaticData field, dumped reflectively (no method is invoked);
//   "l10n:prefix"   every localized text whose key starts with the prefix, from
//                   StaticDataLocalization and ClientLocalization.
inline std::string export_static_sections(const ManagedRuntime& model, void* static_data, const std::wstring& parameter,
                                          const std::function<void(const char*)>& progress) {
    std::vector<std::string> items;
    std::string current;
    for (const wchar_t c : parameter) {
        if (c == L',') {
            if (!current.empty()) items.push_back(current);
            current.clear();
        } else {
            current += static_cast<char>(c);
        }
    }
    if (!current.empty()) items.push_back(current);

    ReflectiveJson dump(model, 14, 4096);
    const auto header = static_cast<std::size_t>(model.api<std::uintptr_t (*)()>("il2cpp_array_object_header_size")());
    std::string out = "\"sections\":{";
    bool first = true;
    std::vector<std::string> prefixes;
    for (const std::string& item : items) {
        if (item.rfind("l10n:", 0) == 0) {
            prefixes.push_back(item);
            continue;
        }
        progress(item.c_str());
        if (!first) out += ',';
        first = false;
        out += ReflectiveJson::quoted(item) + ':';
        try {
            if (item == "fields") {
                auto get_fields = model.api<void* (*)(void*, void**)>("il2cpp_class_get_fields");
                auto field_name = model.api<const char* (*)(void*)>("il2cpp_field_get_name");
                auto field_type = model.api<const void* (*)(void*)>("il2cpp_field_get_type");
                auto type_name = model.api<char* (*)(const void*)>("il2cpp_type_get_name");
                auto free = model.api<void (*)(void*)>("il2cpp_free");
                auto parent_of = model.api<void* (*)(void*)>("il2cpp_class_get_parent");
                std::string list = "{";
                bool first_field = true;
                for (void* klass = model.object_class(static_data); klass; klass = parent_of(klass)) {
                    void* iterator = nullptr;
                    while (void* field = get_fields(klass, &iterator)) {
                        char* type = type_name(field_type(field));
                        if (!first_field) list += ',';
                        first_field = false;
                        list += ReflectiveJson::quoted(field_name(field)) + ':' + ReflectiveJson::quoted(type ? type : "?");
                        if (type) free(type);
                    }
                }
                out += list + '}';
            } else {
                // "A.B.C": a field of a field (StageData.Settings.FoggyForestSettings).
                void* object = static_data;
                std::size_t start = 0;
                while (object) {
                    const std::size_t dot = item.find('.', start);
                    const std::string name = item.substr(start, dot == std::string::npos ? std::string::npos : dot - start);
                    object = model.get<void*>(object, name.c_str());
                    if (dot == std::string::npos) break;
                    start = dot + 1;
                }
                out += dump.json(object);
            }
        } catch (const std::exception& error) {
            out += ReflectiveJson::quoted(std::string("error: ") + error.what());
        }
    }
    out += '}';

    if (!prefixes.empty()) {
        progress("texts");
        out += ",\"texts\":{";
        bool first_text = true;
        for (const char* dictionary : {"StaticDataLocalization", "ClientLocalization"}) {
            try {
                void* texts = model.get<void*>(static_data, dictionary);
                void* entries = texts ? model.get<void*>(texts, "_entries") : nullptr;
                const int count = texts ? model.get<int>(texts, "_count") : 0;
                if (!entries || count <= 0) continue;
                auto object_class = model.api<void* (*)(void*)>("il2cpp_object_get_class");
                auto element_class = model.api<void* (*)(void*)>("il2cpp_class_get_element_class");
                auto element_size = model.api<int (*)(void*)>("il2cpp_class_array_element_size");
                auto field_from_name = model.api<void* (*)(void*, const char*)>("il2cpp_class_get_field_from_name");
                auto field_offset = model.api<std::size_t (*)(void*)>("il2cpp_field_get_offset");
                void* entry = element_class(object_class(entries));
                const auto size = static_cast<std::size_t>(element_size(entry));
                void* hash_field = field_from_name(entry, "hashCode");
                void* key_field = field_from_name(entry, "key");
                void* value_field = field_from_name(entry, "value");
                const auto* data = static_cast<const unsigned char*>(entries) + header;
                constexpr std::size_t kHeader = 16;
                for (int index = 0; hash_field && key_field && value_field && index < count; ++index) {
                    const unsigned char* item = data + index * size;
                    if (*reinterpret_cast<const std::int32_t*>(item + field_offset(hash_field) - kHeader) < 0) continue;
                    void* key = *reinterpret_cast<void* const*>(item + field_offset(key_field) - kHeader);
                    void* value = *reinterpret_cast<void* const*>(item + field_offset(value_field) - kHeader);
                    const std::string name = model.string_value(key);
                    bool matches = false;
                    for (const std::string& prefix : prefixes) matches = matches || name.rfind(prefix, 0) == 0;
                    if (!matches) continue;
                    if (!first_text) out += ',';
                    first_text = false;
                    out += ReflectiveJson::quoted(name) + ':' + dump.json(value);
                }
            } catch (const std::exception& error) {
                if (!first_text) out += ',';
                first_text = false;
                out += ReflectiveJson::quoted(std::string("error:") + dictionary) + ':' + ReflectiveJson::quoted(error.what());
            }
        }
        out += '}';
    }
    out += ",\"enums\":" + dump.enums() + ",\"truncated\":" + std::to_string(dump.truncated);
    return out;
}
