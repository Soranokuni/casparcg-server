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

// PlayOut fork: a queued clip that is opened when its turn comes near. See PLAYOUT-FORK.md.

#pragma once

#include "frame_producer.h"

#include <common/memory.h>

#include <functional>
#include <string>

namespace caspar { namespace core {

using late_factory_t = std::function<spl::shared_ptr<frame_producer>()>;

// Holds no file, decoder or picture until open() is called. The factory then runs once, on a worker
// thread, so a slow disk never blocks a tick. Until the file is open the producer is not ready; when
// the factory fails, has_failed() is true. name is what name() returns before that.
spl::shared_ptr<frame_producer> create_late_producer(std::wstring name, std::wstring path, late_factory_t factory);

// How many waiting items of a layer (the background and the head of the queue) hold an open producer:
// <playout><queue-open> in casparcg.config. 0 = all of them.
int queue_open_limit();

}} // namespace caspar::core
