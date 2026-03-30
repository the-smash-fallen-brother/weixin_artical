document.getElementById('generateForm').addEventListener('submit', async function (e) {
  e.preventDefault();
  // ... fetch POST
  const data = await res.json();
  if (data.success) {
    document.getElementById('previewContent').innerHTML = data.html;
    // 显示结果
  }
});

function showPreview() {
  document.getElementById('previewModal').style.display = 'flex';
}