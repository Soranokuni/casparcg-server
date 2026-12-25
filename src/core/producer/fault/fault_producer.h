/*
 * Copyright (c) 2026 PlayOutVue contributors
 *
 * This file is part of CasparCG (www.casparcg.com).
 *
 * CasparCG is free software: you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation, either version 3 of the License, or
 * (at your option) any later version.
 *
 * CasparCG is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with CasparCG. If not, see <http://www.gnu.org/licenses/>.
 */

// PlayOut fork: a test producer that fails on purpose. See PLAYOUT-FORK.md in the repository root.

#pragma once

#include "../frame_producer.h"

#include <common/memory.h>

#include <string>
#include <vector>

namespace caspar { namespace core {

// [FAULT] THROW <n> <clip> [parameters]: plays <clip> and throws instead of delivering frame <n>
// (0 = the first one). Registered only when <playout><fault-injection> is true in casparcg.config.
spl::shared_ptr<frame_producer> create_fault_producer(const frame_producer_dependencies& dependencies,
                                                      const std::vector<std::wstring>&   params);

}} // namespace caspar::core
