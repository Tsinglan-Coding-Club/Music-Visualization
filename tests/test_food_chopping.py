"""精致火锅食材贴图（整菜/切片）、菜刀挥砍与切菜飞片链路的单元测试。"""

from pathlib import Path
from types import SimpleNamespace
import random
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from rhythm_game.food_sprites import (
    ASSET_DIR, FOOD_KINDS, KNIFE_ASPECT, knife_chop_pose, knife_draw_center,
)
from rhythm_game.hotpot_ui import GOLD, HotpotStage
from rhythm_game.launcher_ui import LauncherStage, PlayerVisual, RowSpec
from rhythm_game.stage_ui import Stage32x10


class FoodAssetsTests(unittest.TestCase):
    def test_all_whole_slice_and_knife_pngs_are_valid_transparent_rgba(self):
        expected = [f"{kind}_{variant}.png" for kind in FOOD_KINDS for variant in ("whole", "slice")]
        expected.append("knife.png")
        for filename in expected:
            path = ASSET_DIR / filename
            self.assertTrue(path.exists(), f"缺少贴图文件: {path}")
            with Image.open(path) as img:
                self.assertEqual(img.mode, "RGBA")
                arr = np.asarray(img)
                if filename == "knife.png":
                    self.assertEqual(img.size, (320, 180))
                else:
                    self.assertEqual(img.size, (256, 256))
                # 四角应保持完全透明，主体中心区域存在不透明像素
                for cy, cx in ((0, 0), (0, -1), (-1, 0), (-1, -1)):
                    self.assertEqual(int(arr[cy, cx, 3]), 0, f"{filename} 角落未透明")
                h, w = arr.shape[:2]
                center_alpha = arr[h // 4 : 3 * h // 4, w // 4 : 3 * w // 4, 3]
                self.assertGreater(int((center_alpha > 200).sum()), 500, f"{filename} 中心主体为空")

    def test_each_food_slice_is_visually_distinct_from_whole(self):
        for kind in FOOD_KINDS:
            with Image.open(ASSET_DIR / f"{kind}_whole.png") as w_im, \
                 Image.open(ASSET_DIR / f"{kind}_slice.png") as s_im:
                w_arr = np.asarray(w_im, dtype=np.float32)
                s_arr = np.asarray(s_im, dtype=np.float32)
                mean_diff = float(np.abs(w_arr - s_arr).mean())
                self.assertGreater(mean_diff, 8.0, f"{kind} 的切片图与整菜图过于接近")


class KnifeAndChoppingTests(unittest.TestCase):
    def test_knife_chop_pose_curve(self):
        idle_before = knife_chop_pose(-0.5)
        idle_after = knife_chop_pose(0.4)
        self.assertEqual(idle_before, (-40.0, 0.0, 0.0))
        self.assertEqual(idle_after, (-40.0, 0.0, 0.0))

        strike_angle, strike_dy, strike_flash = knife_chop_pose(0.055)
        self.assertAlmostEqual(strike_angle, 10.0, places=2)
        self.assertGreater(strike_dy, 0.08)
        self.assertGreater(strike_flash, 0.5)

        recover_angle, recover_dy, recover_flash = knife_chop_pose(0.20)
        self.assertGreater(recover_angle, -40.0)
        self.assertLess(recover_angle, 10.0)
        self.assertGreater(recover_dy, 0.0)
        self.assertEqual(recover_flash, 0.0)

    def test_knife_draw_center_preserves_pivot_across_angles(self):
        cx0, cy0 = knife_draw_center(100.0, 200.0, 120.0, 120.0 * KNIFE_ASPECT, -40.0)
        cx1, cy1 = knife_draw_center(100.0, 200.0, 120.0, 120.0 * KNIFE_ASPECT, 10.0)
        self.assertNotAlmostEqual(cx0, cx1)
        self.assertNotAlmostEqual(cy0, cy1)

    def _make_stage(self, cls=LauncherStage):
        window = SimpleNamespace(
            controller=SimpleNamespace(
                config=SimpleNamespace(lookahead_seconds=3.0, window_ms=100.0),
            ),
            _point=lambda x, y: (x, y),
            _scale=1.0,
            _rounded_fill=Mock(),
            _card=Mock(),
            _circle=Mock(),
        )
        with patch.object(HotpotStage, "__init__", lambda self, w: setattr(self, "w", w)):
            stage = cls(window)
        stage.rng = random.Random(7)
        stage._now = 10.0
        stage._position = 5.0
        stage._rings = []
        stage._particles = []
        stage._spawn_particles = Mock()
        stage._ellipse = Mock()
        stage._line = Mock()
        stage._polygon = Mock()
        return stage

    def test_single_player_launch_creates_slice_slash_and_cut_piece(self):
        stage = self._make_stage(LauncherStage)
        target = SimpleNamespace(index=2, time=5.0, denominator=4, dots=0, duration_beats=None)
        stage._launch(target, 0.0, False, GOLD, True)

        self.assertEqual(len(stage._flying), 1)
        self.assertTrue(stage._flying[0].sliced)
        self.assertEqual(stage._flying[0].kind, "mushroom")
        self.assertEqual(len(stage._slashes), 1)
        self.assertEqual(len(stage._cut_pieces), 1)
        self.assertEqual(stage._cut_pieces[0].kind, "mushroom")

        # 飞行完成落锅后，锅内食材保留 sliced=True
        stage._update_physics(2.0)
        self.assertEqual(len(stage._flying), 0)
        self.assertEqual(len(stage._landed), 1)
        self.assertTrue(stage._landed[0].sliced)
        self.assertEqual(len(stage._slashes), 0)
        self.assertEqual(len(stage._cut_pieces), 0)

    def test_single_player_miss_drops_whole_food(self):
        stage = self._make_stage(LauncherStage)
        target = SimpleNamespace(index=0, time=5.0, denominator=4, dots=0, duration_beats=None)
        stage._combo = 4
        stage._find_target = Mock(return_value=target)
        stage._on_miss(0, False)

        self.assertEqual(len(stage._dropped), 1)
        self.assertEqual(stage._dropped[0].kind, "tomato")
        self.assertEqual(len(stage._slashes), 0)
        self.assertEqual(len(stage._cut_pieces), 0)

    def test_multiplayer_hit_spawns_chop_effects(self):
        stage = self._make_stage(Stage32x10)
        target = SimpleNamespace(index=3, time=5.0, denominator=4, dots=0, duration_beats=None)
        slot = SimpleNamespace(
            index=1,
            session=SimpleNamespace(preparation_targets=(), score_chart=SimpleNamespace(targets=(target,))),
            chart=SimpleNamespace(targets=(target,)),
            last_error_ms=8.0,
        )
        vis = PlayerVisual(index=1)
        row = RowSpec(
            index=1, row_top=200, box_top=200, box_h=94, head_y=269, rest_y=246,
            duration_y=284, belt_top=299, belt_h=52, belt_item_y=325,
            notation_scale=0.54, rest_size=48, food_scale=0.88,
        )
        stage._multi_target_event(
            slot, vis, row, 3, prep=False, hit=True, accent=(102, 186, 255),
            launch_x=1084.0, pot_x=648.0, broth_cy=458.0, pot_scale=0.8,
        )
        self.assertEqual(len(stage._flying), 1)
        self.assertTrue(stage._flying[0].sliced)
        self.assertEqual(stage._flying[0].kind, "cabbage")
        self.assertEqual(len(stage._slashes), 1)
        self.assertEqual(len(stage._cut_pieces), 1)

    def test_draw_food_selects_whole_or_slice_texture_when_ctx_present(self):
        stage = self._make_stage(LauncherStage)
        stage.w.ctx = object()
        whole_tex = object()
        slice_tex = object()
        stage._food_sprites = {"tomato_whole": whole_tex, "tomato_slice": slice_tex}

        with patch("rhythm_game.launcher_ui.arcade.draw_texture_rect") as draw_tex:
            stage._draw_food("tomato", 600, 444, 40, sliced=False, angle=0.0)
            stage._draw_food("tomato", 300, 450, 38, sliced=True, angle=25.0)

        self.assertEqual(draw_tex.call_count, 2)
        self.assertIs(draw_tex.call_args_list[0].args[0], whole_tex)
        self.assertIs(draw_tex.call_args_list[1].args[0], slice_tex)
        self.assertEqual(draw_tex.call_args_list[1].kwargs["angle"], 25.0)

    def test_draw_launcher_uses_knife_fallback_without_gl_ctx(self):
        stage = self._make_stage(LauncherStage)
        stage._flick_at = stage._now - 0.04
        stage._draw_launcher()
        self.assertTrue(stage._polygon.called)


if __name__ == "__main__":
    unittest.main()
