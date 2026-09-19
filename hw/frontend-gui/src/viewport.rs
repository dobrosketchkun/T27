//! Presentation geometry; guest resolution stays fixed.
#[derive(Debug, PartialEq)]
pub struct Viewport { pub x: u32, pub y: u32, pub width: u32, pub height: u32 }
impl Viewport {
    pub fn fit(sw: u32, sh: u32, dw: u32, dh: u32) -> Self {
        let (width, height) = if u64::from(dw) * u64::from(sh) <= u64::from(dh) * u64::from(sw) {
            (dw, (u64::from(dw) * u64::from(sh) / u64::from(sw)).max(1) as u32)
        } else {
            ((u64::from(dh) * u64::from(sw) / u64::from(sh)).max(1) as u32, dh)
        };
        Self { x: (dw - width) / 2, y: (dh - height) / 2, width, height }
    }
    pub fn point(&self, x: f64, y: f64, sw: u32, sh: u32) -> (i64, i64) {
        (((x - f64::from(self.x)) * f64::from(sw) / f64::from(self.width)).floor().clamp(0.0, f64::from(sw - 1)) as i64,
         ((y - f64::from(self.y)) * f64::from(sh) / f64::from(self.height)).floor().clamp(0.0, f64::from(sh - 1)) as i64)
    }
    pub fn paint(&self, source: &[u32], sw: u32, sh: u32, target: &mut [u32], stride: u32) {
        target.fill(0x0018202c);
        for y in 0..self.height {
            let sy = u64::from(y) * u64::from(sh) / u64::from(self.height);
            let row = ((y + self.y) * stride + self.x) as usize;
            for x in 0..self.width {
                let sx = u64::from(x) * u64::from(sw) / u64::from(self.width);
                target[row + x as usize] = source[(sy * u64::from(sw) + sx) as usize];
            }
        }
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn fits_up_down_and_maps_pointer() {
        for (dw,dh) in [(1920,1080),(640,360),(1600,1200),(800,1200)] {
            let v=Viewport::fit(1280,720,dw,dh);
            assert!(v.width<=dw && v.height<=dh);
            assert_eq!(v.point(f64::from(v.x+v.width/2),f64::from(v.y+v.height/2),1280,720),(640,360));
            assert_eq!(v.point(-100.0,-100.0,1280,720),(0,0));
            assert_eq!(v.point(f64::from(dw+100),f64::from(dh+100),1280,720),(1279,719));
        }
    }
    #[test]
    fn scaling_preserves_corners_and_letterboxes() {
        let v=Viewport::fit(2,2,8,4); let mut pixels=vec![0;32];
        v.paint(&[1,2,3,4],2,2,&mut pixels,8);
        assert_eq!((pixels[2],pixels[5],pixels[26],pixels[29]),(1,2,3,4));
        assert_eq!(pixels[0],0x0018202c);
        let small=Viewport::fit(4,4,2,2); let mut out=vec![0;4];
        small.paint(&(0..16).collect::<Vec<_>>(),4,4,&mut out,2);
        assert_eq!(out,vec![0,2,8,10]);
    }
}
